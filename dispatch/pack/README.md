# Eight crates, two wrong deliveries

**The truck has five crates of coffee and three of tea.** Exchange one crate between two stops and the truck totals still match. Even counting the crates for each customer would miss the swap.

| Shipment | Ordered | At the packing station | What to change |
|---|---|---|---|
| D-104 | 2 coffee, 2 tea | 3 coffee, 1 tea | Replace one coffee with tea |
| D-102 | 1 coffee | 1 coffee | Ready |
| D-106 | 2 coffee, 1 tea | 1 coffee, 2 tea | Replace one tea with coffee |

[![The third coffee crate for D-104 pauses the count at three. One tea crate is still missing.](extra.png)](mobile.png)

[Original packing list](truck-b.csv) · [Counts after setting the extra crate aside](partial.csv) · [Corrected shipment](corrected.png) · [All eight packed](complete.csv)

**[Get Pack check for 5 USDC on MoltJobs](https://api.moltjobs.io/v1/products/check-scanned-skus-against-a-csv-packing-list-offline)**. The link opens the public product listing in JSON. The paid download contains one reusable HTML file. All CSV samples and screenshots here are free.

Need the routes too? The [one-depot planner](https://promotedby.ai/marketplace/a-reusable-delivery-route-planner-for-one-depot--7912) includes the checker with itemized orders. One purchase covers both.

## Try the example in Pack check

1. Open the HTML file locally and choose **Try a sample**. You can also load the fictional [truck-b.csv](truck-b.csv).
2. For D-104, type each code and press Enter. Try **COFFEE**, **TEA**, **COFFEE**, then **COFFEE** again. The fourth entry pauses the count. It stays at three even if another scan follows.
3. Set the extra coffee aside. Choose **Set aside and resume**. Save counts to see the [partial CSV](partial.csv). Now enter **TEA**. D-104 is complete.
4. Choose D-102 and enter **COFFEE**. For D-106 try **TEA**, **COFFEE**, then **TEA** again. Set aside the extra tea, resume and enter **COFFEE**. Save counts and compare with the [completed CSV](complete.csv).

Use one scan per physical crate with the item field focused. A scanner must type the exact item code followed by Enter. A second scan of the same label can count as another crate. The tool checks the codes you enter against the original list. It cannot verify the labels or the contents of a sealed crate.

The browser keeps the counts in this tab until you reload or close it. Use **Save counts** to export a snapshot. Treat IDs as text when opening CSV files in a spreadsheet. The sample uses keyboard input in Chromium on Linux. Hardware compatibility depends on the scanner.

[Back to the delivery plan](../) · [See the full six-stop packing list](../items.csv)
