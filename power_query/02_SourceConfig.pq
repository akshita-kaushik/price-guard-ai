// One row per regional export: column mapping, date format and locale.
// This table is the single place to maintain when a region changes its export.
let
    Config = #table(
        {"file", "mapping", "dateFormat", "culture"},
        {
          {"DACH_Export.csv",        {{"Beleg-Nr","txn_id"},{"Land","market"},{"Material","sku"},{"Datum","date"},{"Menge","qty"},{"Nettopreis","net_local"},{"Währung","ccy"}}, "dd.MM.yyyy", "de-DE"},
          {"WestEU_sales.xlsx",      {{"Invoice","txn_id"},{"Country","market"},{"SKU","sku"},{"Invoice Date","date"},{"Qty","qty"},{"Net Price","net_local"},{"Currency","ccy"}}, "yyyy-MM-dd", "en-GB"},
          {"NordicCEE_extract.csv",  {{"DOC_ID","txn_id"},{"COUNTRY","market"},{"ITEM","sku"},{"DATE","date"},{"QTY","qty"},{"NET_PRICE","net_local"},{"CURR","ccy"}}, "yyyyMMdd", "en-US"},
          {"Americas_orders.xlsx",   {{"Order ID","txn_id"},{"Market","market"},{"Product Code","sku"},{"Order Date","date"},{"Units","qty"},{"Unit Net Price","net_local"},{"Currency","ccy"}}, "MM/dd/yyyy", "en-US"},
          {"APAC_transactions.xlsx", {{"id","txn_id"},{"market","market"},{"sku","sku"},{"date","date"},{"qty","qty"},{"price_local","net_local"},{"ccy","ccy"}}, null, "en-US"},
          {"MEA_report.csv",         {{"Ref","txn_id"},{"Country","market"},{"Item","sku"},{"Date","date"},{"Quantity","qty"},{"Price","net_local"},{"CCY","ccy"}}, "dd/MM/yyyy", "en-GB"}
        })
in
    Config
