// Rule-based plausibility checks. Each rule = one custom column, then unpivot to one row per finding.
let
    Src        = Transactions,
    RefPrice   = Table.Group(Table.SelectRows(Src, each [occurrence] = 1 and [qty] > 0 and [net_eur] <> null),
                    {"market","sku"}, {{"ref_price", each List.Median([net_eur]), type number}}),
    WithRef    = Table.ExpandTableColumn(Table.NestedJoin(Src, {"market","sku"}, RefPrice, {"market","sku"}, "r", JoinKind.LeftOuter), "r", {"ref_price"}),
    Ratio      = Table.AddColumn(WithRef, "ratio", each try [net_eur] / [ref_price] otherwise null, type number),
    Rules      = Table.AddColumn(Ratio, "rule", each
        if [net_local] = null                          then "DQ-01 Missing price"
        else if [qty] < 0                              then "DQ-02 Negative quantity"
        else if [occurrence] > 1                       then "DQ-03 Duplicate transaction"
        else if [region] = null                        then "DQ-04 Unknown market"
        else if [ccy] <> [currency]                    then "DQ-06 Currency mismatch"
        else if [discount] > [max_discount] + 0.01     then "PL-01 Discount above policy"
        else if [ratio] > 4 or [ratio] < 0.25          then "PL-02 Price far outside corridor"
        else if [ratio] > 1.35 or [ratio] < 0.65       then "PL-03 Price outside dynamic corridor"
        else null, type text),
    Severity   = Table.AddColumn(Rules, "severity", each
        if List.Contains({"DQ-06 Currency mismatch","PL-02 Price far outside corridor"}, [rule]) then "critical"
        else if [rule] = "DQ-03 Duplicate transaction" or [rule] = "PL-03 Price outside dynamic corridor" then "warning"
        else if [rule] <> null then "serious" else null, type text),
    Exceptions = Table.SelectRows(Severity, each [rule] <> null)
in
    Exceptions
// The trend rule (PL-04 discount creep) and the Isolation Forest run in Python:
// rolling baselines per market/family and ML are where Power Query stops being the right tool.
