# IFS ERP demo data model

All data is fictional demo data. Every tool is read-only.

## Concepts
- **Site** (`contract`): a plant or warehouse. Sites: `HEL1` Helsinki Plant, `TMP1` Tampere
  Warehouse, `STO1` Stockholm Distribution.
- **Customer order** (`customer_order` + `customer_order_line`): sales order. Status
  (`objstate`) flow: Planned → Released → Reserved → PartiallyDelivered → Delivered →
  Invoiced, or Cancelled. Order value = sum of `buy_qty_due * sale_unit_price` over lines.
- **Purchase order** (`purchase_order` + `purchase_order_line`): order to a supplier.
  Status: Planned, Released, Confirmed, Arrived, Closed, Cancelled. A line is *open* while
  `arrival_date` is empty and *overdue* when its `planned_receipt_date` has passed.
- **Inventory part** (`inventory_part` + `inventory_part_in_stock`): a part per site with
  `safety_stock`; stock is kept per location. Available = on hand − reserved.
- **Customer / supplier** (`customer_info`, `supplier_info`): ids look like `C1001` and
  `S2001`. Contact e-mail and phone are personal data and are masked in tool output.

## Which tool answers what
| Question | Tool |
|---|---|
| "What orders does customer X have / which orders are Released?" | `search_customer_orders` |
| "How many of part P-101 do we have in Helsinki?" | `get_inventory_level` |
| "Which purchase orders are late / still open for supplier Y?" | `list_open_purchase_orders` |
| "Which supplier delivers on time most reliably?" | `supplier_performance` |
| "Can order CO-00049 ship complete? Which lines are short?" | `get_customer_order` |
| "Which parts are below safety stock, and is a purchase order on the way?" | `inventory_shortages` |
| "What is on PO-00025, has it arrived and how late is it?" | `get_purchase_order` |

## Conventions
- Dates are ISO `YYYY-MM-DD`. Amounts are in the order currency (EUR in the demo data).
- `get_customer_order` checks stock at the order's site; lines for the same part share it in
  line order. `inventory_shortages` counts open PO lines for the same part and site as
  cover; `receipt_overdue` means that cover is already late.
- `get_purchase_order` gives `days_late` per line: arrival minus planned receipt date once
  received, `as_of` minus planned receipt date while open.
- Results are capped (`limit`, max 200 rows); `truncated: true` means more rows exist.
  For `search_customer_orders` and `list_open_purchase_orders`, call again with the same
  filters and `cursor` set to the returned `next_cursor` to get the next page.
- Which tools exist depends on the user's role; a tool you cannot see is not available.
