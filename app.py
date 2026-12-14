from collections import deque

# --- 3. BESTAND & FIFO-EINSTANDSKURS BERECHNEN ---
valid_types = ["Kauf", "Verkauf"]
trades = df[df["Typ"].isin(valid_types) & (df["ISIN"] != "-")].copy()

portfolio_list = []
for isin, group in trades.groupby("ISIN"):
    group = group.sort_values(by="Datum", ascending=True)

    # FIFO-Queue: speichert [Stückzahl, Gesamtkosten_der_Tranche]
    fifo_lots = deque()

    for _, row in group.iterrows():
        stk = row["Stückzahl_num"]
        wert = row["Gesamtwert_num"]
        typ = row["Typ"]

        if typ == "Kauf" and stk > 0:
            fifo_lots.append([stk, wert])
        elif typ == "Verkauf" and stk > 0:
            to_sell = stk
            while to_sell > 1e-9 and fifo_lots:
                lot_qty, lot_cost = fifo_lots[0]
                if lot_qty <= to_sell + 1e-9:
                    to_sell -= lot_qty
                    fifo_lots.popleft()
                else:
                    # Anteilige Kosten der ältesten Tranche reduzieren
                    cost_per_share = lot_cost / lot_qty
                    fifo_lots[0][0] = lot_qty - to_sell
                    fifo_lots[0][1] = lot_cost - (to_sell * cost_per_share)
                    to_sell = 0.0

    bestand = sum(lot[0] for lot in fifo_lots)
    investiert = sum(lot[1] for lot in fifo_lots)

    if bestand > 0.001:
        einstandskurs = investiert / bestand
        name = group["Name"].iloc[-1]
        first_buy_date = group[group["Typ"] == "Kauf"]["Datum"].min()
        portfolio_list.append({
            "ISIN": isin,
            "Name": name,
            "Bestand": bestand,
            "Netto_Invest": max(0.0, investiert),
            "Einstandskurs (€)": einstandskurs,
            "First_Buy": first_buy_date
        })
