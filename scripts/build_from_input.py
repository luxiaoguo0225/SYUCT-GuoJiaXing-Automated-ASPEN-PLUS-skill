"""Open an Aspen Plus input file, run it, and save case + report."""

from __future__ import annotations

import argparse
import os

from aspen_plus_bridge import AspenPlus


def read(apwn, path):
    node = apwn.Tree.FindNode(path)
    return node.Value, node.UnitString


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inp", required=True, metavar="PATH")
    parser.add_argument("--property-gate-request", required=True, metavar="PATH", help="Current P00/P01 property admission request")
    parser.add_argument("--save", metavar="PATH", help="save .apwz copy")
    parser.add_argument("--report", metavar="PATH", help="export .rep report")
    args = parser.parse_args()

    aspen = AspenPlus()
    try:
        aspen.open(args.inp)
        print("Opened:", args.inp)
        aspen.run(property_gate_request=args.property_gate_request)
        apwn = aspen.app
        print("Run2 OK")

        for stream in aspen.list_streams():
            print(f"\nStream {stream}")
            for var in ("RES_TEMP", "RES_PRES", "RES_MOLEFLOW", "RES_MASSFLOW"):
                try:
                    value, unit = read(apwn, f"\\Data\\Streams\\{stream}\\Output\\{var}")
                    print(f"  {var} = {value!r} [{unit}]")
                except Exception as exc:
                    print(f"  {var} = <{exc}>")

        if args.report:
            apwn.Export(2, os.path.abspath(args.report))
            print("\nReport:", os.path.abspath(args.report))
        if args.save:
            apwn.SaveAs2(os.path.abspath(args.save), True)
            print("Case:", os.path.abspath(args.save))
    finally:
        aspen.close()


if __name__ == "__main__":
    main()
