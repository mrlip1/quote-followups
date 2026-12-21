# Six deliveries, two dispatch sheets

Move D-102 to trip B and D-105 to trip A. Each trip leaves with eight crates and returns empty. Both trips stay on their own side of the depot.

[See the dispatch CSV](dispatch.csv) · [Check the original orders](orders.csv)

| Trip | Delivery order after the swap | Crates left after each stop | Distance before | Distance after |
|---|---|---|---:|---:|
| A | D-101 → D-105 → D-103 | 4 → 3 → 0 | 26.85 | 16.00 |
| B | D-104 → D-102 → D-106 | 4 → 3 → 0 | 26.85 | 16.00 |
| **Total** | **6 deliveries** | **0 left** | **53.70** | **32.00** |

On trip A, the first stop is three units away. Drop four crates, drive another three units, drop one, then drive five units to deliver the last three. The return adds five more units. The CSV keeps the shipment IDs and lists each leg and the running distance.

These are fictional shipments on a flat grid. Both trips start and finish at (0, 0). The original route visits each trip's rows in file order. Each straight leg is rounded to two decimals before adding it to the total. Road distances and real savings depend on your data.

## Print one trip

Run from the repository root with Python 3.10 or later. The [checker](manifest.py) compares two fixed plans for this sample. It checks both trips before printing even one sheet, so a missing shipment, a repeat or an overload on either trip stops the export.

```sh
python3 -B dispatch/manifest.py --trip A
python3 -B dispatch/manifest.py --original
python3 -B dispatch/manifest.py
python3 -B -m unittest -v test_dispatch
```

## Plan tomorrow's deliveries

[Order a reusable planner for one depot and up to 150 stops](https://promotedby.ai/marketplace/a-reusable-delivery-route-planner-for-one-depot--7912). Send a fictional CSV or JSON sample with shipment IDs, quantities, vehicle capacity and either planar coordinates or your own distance matrix. Keep customer names and street addresses out of the sample.

The paid package includes a Python planner using PyVRP, a checker, CSV dispatch sheets and instructions to run the next batch locally. It assumes one capacity for all vehicles. Traffic, time windows, geocoding and navigation are outside the package.
