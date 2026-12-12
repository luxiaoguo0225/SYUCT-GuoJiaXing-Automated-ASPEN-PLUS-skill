"""Aspen Plus V14 COM automation bridge.

Requires: Windows + Aspen Plus V14 + pywin32
  python -m pip install pywin32

Example:
  python aspen_plus_bridge.py --open reviewed.apwz --capture-property-readback work/native.json
  python aspen_plus_bridge.py --open reviewed.apwz --run --property-gate-request work/process-gate-request.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from capture_property_readback import capture_property_readback
from check_process_gate import digest, evaluate_gate, load


def _com_module():
    try:
        import win32com.client
    except ImportError:
        sys.exit("pywin32 is required. Run: python -m pip install pywin32")
    return win32com.client


class AspenPlus:
    """Thin wrapper around the Apwn.Document COM interface."""

    def __init__(self):
        com = _com_module()
        self.app = com.DispatchEx("Apwn.Document")
        self.app.SuppressDialogs = 1

    def open(self, path: str) -> "AspenPlus":
        self.opened_input_sha256 = None
        source = Path(path).resolve()
        opened_hash = digest(source)
        self.app.InitFromFile2(str(source), True)
        if digest(source) != opened_hash:
            raise ValueError('Aspen input changed while opening. Reopen an unchanged work copy.')
        self.opened_input_sha256 = opened_hash
        self.input_modified = False
        return self

    def readback(self):
        try:
            return capture_property_readback(self.app)
        except Exception as exc:
            raise ValueError(f'Could not capture live Aspen property input: {exc}') from exc

    def property_evidence(self):
        if not getattr(self, 'opened_input_sha256', None) or self.input_modified:
            raise ValueError('Open a saved input before capturing review evidence')
        return {'input_sha256': self.opened_input_sha256, 'state': self.readback()}

    def run(self, async_run: bool = False, *, property_gate_request=None) -> "AspenPlus":
        self.last_property_gate = None
        self.last_run_dispatched = False
        if property_gate_request is None:
            raise ValueError('Complete P00/P01 and provide property_gate_request before process Run2')
        if not getattr(self, 'opened_input_sha256', None):
            raise ValueError('Open a reviewed Aspen input before process Run2')
        verdict = evaluate_gate(load(property_gate_request),
                                opened_input_sha256=self.opened_input_sha256,
                                readback=self.readback)
        if verdict['process_run_allowed'] and self.input_modified:
            verdict = {**verdict, 'next_state': 'PROPERTIES', 'process_run_allowed': False,
                       'reason': 'Save and reopen after editing before process Run2'}
        self.last_property_gate = verdict
        if not verdict['process_run_allowed']:
            raise ValueError('Return to P00 before process Run2: ' + json.dumps(verdict, ensure_ascii=False))
        self.last_run_dispatched = True
        self.app.Run2(async_run)
        return self

    def node(self, path: str):
        return self.app.Tree.FindNode(path)

    def get(self, path: str):
        node = self.node(path)
        return node.Value, node.UnitString

    def set(self, path: str, value) -> "AspenPlus":
        node = self.node(path)
        self.input_modified = True
        node.Value = value
        return self

    def save_as(self, path: str) -> "AspenPlus":
        self.app.SaveAs2(os.path.abspath(path), True)
        return self

    def list_streams(self):
        node = self.node("\\Data\\Streams")
        return [element.Name for element in node.Elements if element.Name]

    def close(self) -> None:
        try:
            self.app.Quit()
        except Exception:
            pass


def _coerce(value: str):
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def _demo(property_gate_request):
    case = (
        r"C:\Program Files\AspenTech\Aspen Plus V14.0\GUI\Examples"
        r"\Midstream\sour.apwz"
    )
    aspen = AspenPlus()
    try:
        aspen.open(case)
        print("Opened:", case)

        def report(label):
            print(f"\n{label}")
            for path in (
                r"\Data\Streams\FEED\Input\TEMP\MIXED",
                r"\Data\Streams\FEED\Input\PRES\MIXED",
                r"\Data\Streams\FEED\Output\RES_TEMP",
                r"\Data\Streams\BOT1\Output\RES_TEMP",
                r"\Data\Streams\BOT2\Output\RES_TEMP",
            ):
                value, unit = aspen.get(path)
                print(f"  {path} = {value!r} [{unit}]")

        report("BEFORE")
        print("\nSet FEED Input TEMP -> 50 C")
        aspen.run(property_gate_request=property_gate_request)
        print("Run2 OK")
        report("AFTER")

        out = os.path.join(os.getcwd(), "aspen_demo_result.apwz")
        aspen.save_as(out)
        print("\nSaved:", out)
    finally:
        aspen.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Drive Aspen Plus V14 through COM automation."
    )
    parser.add_argument("--open", metavar="PATH", help="case file (.bkp/.apwz)")
    parser.add_argument("--run", action="store_true", help="run the simulation")
    parser.add_argument("--property-gate-request", metavar="PATH", help="P00/P01 and current property readback request JSON")
    parser.add_argument("--capture-property-readback", metavar="JSON", type=Path,
                        help="write native property evidence from the opened work copy")
    parser.add_argument(
        "--get", nargs="+", metavar="PATH", help="variable paths to read"
    )
    parser.add_argument(
        "--set", nargs="+", metavar="PATH=VALUE", help="variable paths to write"
    )
    parser.add_argument("--save", metavar="PATH", help="save result copy")
    parser.add_argument("--streams", action="store_true", help="list stream names")
    parser.add_argument("--demo", action="store_true", help="run built-in demo")
    args = parser.parse_args(argv)

    if (args.run or args.demo) and not args.property_gate_request:
        parser.error('--run/--demo requires --property-gate-request after P00/P01')

    if args.demo:
        _demo(args.property_gate_request)
        return
    if not args.open:
        parser.error("--open PATH is required (or use --demo)")

    aspen = AspenPlus()
    try:
        aspen.open(args.open)
        print("Opened:", args.open)
        if args.capture_property_readback:
            if args.capture_property_readback.suffix.lower() != '.json':
                parser.error('--capture-property-readback must name a separate JSON file')
            evidence = aspen.property_evidence()
            with args.capture_property_readback.open('x', encoding='utf-8') as handle:
                json.dump(evidence, handle, ensure_ascii=False, indent=2)
        if args.streams:
            print("\nStreams:", ", ".join(aspen.list_streams()))
        for item in args.set or []:
            path, _, value = item.rpartition("=")
            if not path:
                parser.error(f"--set expects PATH=VALUE, got: {item}")
            aspen.set(path, _coerce(value))
            print(f"Set {path} = {value}")
        if args.run:
            aspen.run(property_gate_request=args.property_gate_request)
            print("Run2 OK")
        for path in args.get or []:
            value, unit = aspen.get(path)
            print(f"{path} = {value!r} [{unit}]")
        if args.save:
            aspen.save_as(args.save)
            print("Saved:", os.path.abspath(args.save))
    finally:
        aspen.close()


if __name__ == "__main__":
    main()
