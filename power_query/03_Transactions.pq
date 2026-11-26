// Combines all regional files from the SharePoint/OneDrive folder, standardises and enriches them.
let
    Folder     = Folder.Files(#"RawFolderPath"),            // parameter, e.g. C:\PriceGuard\data\raw
    Joined     = Table.NestedJoin(Folder, {"Name"}, SourceConfig, {"file"}, "cfg", JoinKind.Inner),
    Loaded     = Table.AddColumn(Joined, "Data", each
                    fnLoadSource([Content], [Name], [cfg]{0}[mapping], [cfg]{0}[dateFormat], [cfg]{0}[culture])),
    Combined   = Table.Combine(Loaded[Data]),
    // standardise
    CleanText  = Table.TransformColumns(Combined, {
                    {"market", each Text.Proper(Text.Trim(_)), type text},
                    {"sku",    each Text.Upper(Text.Trim(_)), type text},
                    {"ccy",    each Text.Upper(Text.Trim(_)), type text}}),
    Aliases    = Table.ReplaceValue(Table.ReplaceValue(CleanText, "United States", "USA", Replacer.ReplaceValue, {"market"}),
                    "Usa", "USA", Replacer.ReplaceValue, {"market"}),
    // enrich with master data
    WithMkt    = Table.ExpandTableColumn(Table.NestedJoin(Aliases, {"market"}, Markets, {"market"}, "m", JoinKind.LeftOuter),
                    "m", {"region","tier","currency","max_discount","owner"}),
    WithPrice  = Table.ExpandTableColumn(Table.NestedJoin(WithMkt, {"sku"}, PriceList, {"sku"}, "p", JoinKind.LeftOuter),
                    "p", {"family","list_price_eur"}),
    WithFx     = Table.ExpandTableColumn(Table.NestedJoin(WithPrice, {"ccy"}, FxRates, {"currency"}, "f", JoinKind.LeftOuter),
                    "f", {"eur_per_unit"}),
    NetEur     = Table.AddColumn(WithFx, "net_eur", each [net_local] * [eur_per_unit], type number),
    Discount   = Table.AddColumn(NetEur, "discount", each 1 - [net_eur] / [list_price_eur], Percentage.Type),
    Month      = Table.AddColumn(Discount, "month", each Date.ToText([date], "yyyy-MM"), type text),
    // flag duplicates (keep first) with an index per txn_id
    Grouped    = Table.Group(Month, {"txn_id"}, {{"rows", each Table.AddIndexColumn(_, "occurrence", 1, 1)}}),
    Expanded   = Table.ExpandTableColumn(Grouped, "rows", List.RemoveItems(Table.ColumnNames(Month), {"txn_id"}) & {"occurrence"})
in
    Expanded
