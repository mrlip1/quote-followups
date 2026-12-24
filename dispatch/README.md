# What goes on each truck?

**Both trucks carry eight crates.** Driver A needs five crates of tea and three of coffee. Driver B needs the opposite mix.

[Open the loading and delivery sheets](packing.csv) · [See the item counts](items.csv)

| Driver B | Coffee | Tea |
|---|---:|---:|
| Load at the depot | 5 | 3 |
| 08:15 · D-104 | 2 | 2 |
| 08:35 · D-102 | 1 | 0 |
| 09:15 · D-106 | 2 | 1 |

**What if two customers get the wrong item?** Swap one tea crate at D-104 with a coffee crate at D-106. The number of crates still matches at every stop. [See the packing station catch both errors and export the corrected counts](pack/).

Move one coffee crate from D-104 to D-106 on the item list. The truck still has eight crates, but the first customer would get three instead of four. The checker stops before printing either driver's sheet.

```text
D-104: expected 4 crates, item rows total 3
```

[Order a planner for your depot](https://promotedby.ai/marketplace/a-reusable-delivery-route-planner-for-one-depot--7912) with a fictional order file. Include product codes and counts per shipment for itemized sheets and the offline HTML checker. Leave out names and street addresses.

## Try the packing check

Run these commands from the repository root with Python 3.10 or later. To reproduce the mismatch, copy `dispatch/items.csv`, change the two coffee counts from 2 to 1 and 3 respectively, then pass the copy with `--items`.

```sh
python3 -B -m dispatch.packing --trip B
python3 -B -m dispatch.packing --items dispatch/items.csv
python3 -B -m unittest -v test_packing
```

The [example](packing.py) uses the six fictional [orders](orders.csv) and the timed route below. Each product code starts with an uppercase letter and can contain uppercase letters, digits, hyphens and underscores. Use one row per shipment and product, with a positive whole number of crates. The check compares the sum at each stop with the order. To catch a swap that leaves the counts unchanged, [check the actual item codes](pack/) against the original list while packing.

## Can the driver deliver by 09:00?

**D-103 can arrive at 08:40.** The shorter route reaches that customer at 09:30 because the previous stop cannot unload until 09:00. Move D-103 ahead of D-105 and both customers get their deliveries on time.

[Open the timed dispatch sheets](schedule.csv) · [Check the six promised windows](windows.csv)

| Trip A | Shorter route | On time |
|---|---:|---:|
| D-101 | 08:15 | 08:15 |
| D-103 | **09:30, late** | **08:40** |
| D-105 | 09:00 | 09:10 |
| Trip distance | 16 units | 18 units |

Times in the table mark the start of unloading. Trip B keeps its 16-unit route. At D-106 the driver arrives at 09:05, waits ten minutes and starts unloading at 09:15. Both drivers leave at 08:00 with eight crates each and return empty at 09:45. Together they drive 34 units.

## Try the deadline check

From the repository root, run these commands with Python 3.10 or later. The first prints the new schedule. The second checks the shorter plan and deliberately exits with code 1, reporting the 30-minute delay. It prints no dispatch sheet. Use the last command to run the tests.

```sh
python3 -B -m dispatch.windows --trip A
python3 -B -m dispatch.windows --check-only
python3 -B -m unittest -v test_windows test_dispatch
```

The [example](windows.py) tries all six orders of the three stops already assigned to each driver. It picks the shortest feasible order, breaking ties by earlier return and then shipment ID. An early driver waits. Unloading may start at the last minute of the window and takes five minutes here. Travel takes five minutes per grid unit, rounded up to a whole minute per leg. All times are local on the same day.

## How the two loads were chosen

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

The paid package includes a Python planner using PyVRP, a checker, CSV dispatch sheets and instructions to run the next batch locally. It assumes one capacity for all vehicles. For timed deliveries, provide a departure time, travel minutes between locations, unloading minutes and one same-day start window per stop. If the planner finds no feasible schedule, the report flags that before you dispatch. Live traffic, geocoding and navigation are outside the package.
