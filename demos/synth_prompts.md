# How the demo documents were synthesised

Both demo knowledge sets are LLM-synthesised (then hand-edited so that numbers are internally consistent and a few
facts deliberately live in two documents). Prompts used:

## HR demo (`hr/docs/*.md`)
"Write a realistic 350-450 word HR policy document titled '<LEAVE POLICY | CODE OF CONDUCT | TRAVEL & EXPENSES>' for the
shore-based staff of a fictional shipping company, Meridian Maritime Services. Use markdown H1 section headings. Every
paragraph must contain specific, checkable numbers (days, USD amounts, notice periods, deadlines). Make sure that sick
leave and business travel interact in exactly one place. Do NOT mention payroll or tax anywhere."
(The brief then asks for payroll tax advice on purpose: the groundability guard must flag it.)

## Ship-spares demo (`ships/docs/*`)
"Generate a CSV catalogue of 24 marine spare parts with columns part_no, description, category, vessel_class, supplier,
unit_price_usd, lead_time_days, min_order_qty, stock_status, using three fictional suppliers (Helix Marine Supply,
NordPump AS, Pacific Valve Co)." and
"Write two supplier terms-of-supply PDFs (payment terms, volume-discount tiers, freight rules, warranty, return policy,
emergency surcharge) and one internal procurement policy (approval limits, supplier selection, urgent orders). Numbers must
be consistent with the catalogue and different between suppliers so that comparisons require reading several documents."
(The brief asks for a weather-based delivery-risk forecast: no document can support it, but the Open-Meteo tool can -
the guard must mark it tool-served and the factory must attach exactly that tool.)
