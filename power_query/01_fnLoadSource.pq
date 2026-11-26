// Custom function: loads ONE regional export and maps it to the standard schema.
// Every source differs only in its parameters - add a new region = add one row to SourceConfig.
(fileContent as binary, fileName as text, mapping as list, dateFormat as nullable text, culture as text) as table =>
let
    IsCsv     = Text.EndsWith(fileName, ".csv"),
    Raw       = if IsCsv
                then Table.PromoteHeaders(Csv.Document(fileContent,
                        [Delimiter = if culture = "de-DE" then ";" else ",", Encoding = 65001]))
                else Table.PromoteHeaders(Excel.Workbook(fileContent){0}[Data]),
    Trimmed   = Table.TransformColumnNames(Raw, Text.Trim),
    Renamed   = Table.RenameColumns(Trimmed, mapping, MissingField.Ignore),
    Selected  = Table.SelectColumns(Renamed, {"txn_id","market","sku","date","qty","net_local","ccy"}),
    Dated     = Table.TransformColumns(Selected, {"date", each
                    if dateFormat = null then Date.From(_)
                    else Date.FromText(Text.From(_), [Format = dateFormat, Culture = culture]), type date}),
    Typed     = Table.TransformColumnTypes(Dated,
                    {{"qty", Int64.Type}, {"net_local", type number}}, culture),   // culture fixes "1.234,56"
    WithSrc   = Table.AddColumn(Typed, "source", each fileName, type text)
in
    WithSrc
