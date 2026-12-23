/* WorldFin Comprehensive Reversible IT -> EN Translation Layer
 * Preserves original Italian strings in WeakMaps so switching back to IT restores 100% native Italian.
 * Translates static HTML, dynamically fetched API strings, and attributes via debounced MutationObserver.
 */
(function () {
  "use strict";

  var EXACT = {
    // Sidebar & topbar
    "Cicli Macro": "Macro Cycles",
    "Analisi": "Analysis",
    "Sistema": "System",
    "Accesso Pubblico": "Public Access",
    "Notifiche": "Notifications",
    "Impostazioni": "Settings",
    "Notifiche Mercati": "Market Notifications",
    "0 nuove": "0 new",
    "Nessuna nuova notifica": "No new notifications",
    "Segna tutte come lette": "Mark all as read",
    "Impostazioni →": "Settings →",
    "Sblocca funzioni Pro o accedi come Admin": "Unlock Pro features or sign in as Admin",
    "Cerca pagine, strumenti, azioni…": "Search pages, instruments, actions...",

    // Dashboard header & widget drawer
    "Dashboard Mercati & Algoritmi": "Markets & Algorithms Dashboard",
    "Intelligence quantitativa, raccomandazioni algoritmiche multi-agente e posizioni in tempo reale": "Quantitative intelligence, multi-agent algorithmic recommendations, and real-time positions",
    "Widget Dashboard": "Dashboard Widgets",
    "Aggiorna Dati": "Refresh Data",
    "Personalizza Visualizzazione Widget": "Customize Dashboard Widgets",
    "Attiva o disattiva i moduli a piacere": "Toggle modules on or off as needed",
    "🤖 Segnali & Ticker Consigliati": "🤖 Signals & Recommended Tickers",
    "🧠 Fear & Greed & Sentiment": "🧠 Fear & Greed & Sentiment",
    "📊 Watchlist & Movers": "📊 Watchlist & Movers",
    "📈 Curva dei Tassi US": "📈 US Yield Curve",

    // Dashboard algo panel
    "🤖 Ticker Consigliati & Posizioni Algoritmiche": "🤖 Recommended Tickers & Algorithmic Positions",
    "Ticker Consigliati & Posizioni Algoritmiche": "Recommended Tickers & Algorithmic Positions",
    "Sistema Autonomo": "Autonomous System",
    "Portafoglio AI →": "AI Portfolio →",
    "Apri AI Trading Council completo": "Open full AI Trading Council",
    "Sincronizzazione Automatica STOCK Act (Ogni 12 Ore):": "STOCK Act Auto-Sync (Every 12 Hours):",
    "ATTIVA": "ACTIVE",
    "Ultimo controllo:": "Last check:",
    "Prossimo check:": "Next check:",
    "Sincronizza Ora (House Clerk Feed)": "Sync Now (House Clerk Feed)",
    "Consensus Comitato": "Council Consensus",
    "Win Rate Modello": "Model Win Rate",
    "Posizioni Attive": "Active Positions",
    "Capitale Gestito": "Managed Capital",
    "🎯 Ticker Consigliati (": "🎯 Recommended Tickers (",
    "💼 Posizioni Aperte (": "💼 Open Positions (",
    "📜 Cronologia & Grafici (": "📜 History & Charts (",
    "🏛️ Delibera & Statistiche": "🏛️ Deliberation & Stats",
    "Algoritmo System-1 Jev": "System-1 Jev Algorithm",
    "Segnale": "Signal",
    "Prezzo": "Price",
    "Driver Quantistico / Modello": "Quant Driver / Model",
    "Azione": "Action",
    "Azioni": "Actions",
    "Analizza": "Analyze",
    "Analizza →": "Analyze →",
    "Caricamento raccomandazioni algoritmiche...": "Loading algorithmic recommendations...",
    "Quote": "Shares",
    "Prezzo Carico": "Avg Entry",
    "Prezzo Attuale": "Current Price",
    "Controvalore": "Market Value",
    "P&L Non Realizzato": "Unrealized P&L",
    "Caricamento posizioni aperte...": "Loading open positions...",
    "Prezzo In / Out": "Entry / Exit Price",
    "PnL Netto": "Net PnL",
    "Motivo Chiusura": "Exit Reason",
    "Grafico Trade": "Trade Chart",
    "Caricamento cronologia operazioni...": "Loading trade history...",
    "⚡ Screening continuo System-1 Jev • 4 Agenti Fondamentale, Quant, Macro & Growth": "⚡ Continuous System-1 Jev Screening • 4 Agents: Fundamental, Quant, Macro & Growth",
    "Vedi Audit Trail & Ordini →": "View Audit Trail & Orders →",

    // Dashboard Fear & Greed, Sentiment, Macro Cycle, Yield Curve, Watchlist/Movers
    "Paura Estrema": "Extreme Fear",
    "Paura": "Fear",
    "Neutro": "Neutral",
    "Avidità": "Greed",
    "Avidità Estrema": "Extreme Greed",
    "0 Paura Estrema": "0 Extreme Fear",
    "50 Neutro": "50 Neutral",
    "100 Avidità": "100 Greed",
    "Momentum S&P:": "S&P Momentum:",
    "Volatilità VIX:": "VIX Volatility:",
    "Ampiezza Titoli:": "Stock Breadth:",
    "Regime di Sentiment": "Sentiment Regime",
    "REGIME DI SENTIMENT": "SENTIMENT REGIME",
    "Neutro / Consolidamento": "Neutral / Consolidation",
    "Bearish / Prudenza": "Bearish / Caution",
    "Bullish / Espansione": "Bullish / Expansion",
    "Analisi quantitativa basata sull'ampiezza di mercato (% titoli sopra SMA 50), momentum S&P 500 e regime di volatilità implicita VIX.": "Quantitative analysis based on market breadth (% stocks above 50-DMA), S&P 500 momentum, and VIX implied volatility regime.",
    "Ciclo Macroeconomico": "Macroeconomic Cycle",
    "Fase 3: Rallentamento & Disinflazione": "Phase 3: Slowdown & Disinflation",
    "Late Cycle / Transizione Soft Landing (Fed Easing)": "Late Cycle / Soft Landing Transition (Fed Easing)",
    "Rotazione: Healthcare, Utilities": "Rotation: Healthcare, Utilities",
    "Vedi Cicli →": "View Cycles →",
    "Vedi tutte →": "View all →",
    "Caricamento watchlist...": "Loading watchlist...",
    "Caricamento movers...": "Loading movers...",
    "Struttura a Termine Tassi USA & Modello Nelson-Siegel": "US Treasury Term Structure & Nelson-Siegel Model",
    "Caricamento Curva...": "Loading Yield Curve...",
    "Tasso asintotico 30Y": "30Y asymptotic rate",
    "Incurvamento medio termine": "Medium-term curvature",
    "Ultimo aggiornamento: —": "Last updated: —",
    "volatilità sotto controllo": "volatility under control",
    "volatilità elevata": "elevated volatility",
    "vs ieri": "vs yesterday",
    "Normale": "Normal",
    "Invertita": "Inverted",
    "Piatta": "Flat",

    // Dashboard dynamic cards, algo council telemetry & yield-curve KPIs
    "Watchlist — performance oggi": "Watchlist — Today's Performance",
    "Top movers — Universo Lake": "Top Movers — Lake Universe",
    "Pendenza (Slope -β1)": "Slope (-β1)",
    "Spread 10Y − 2Y / Breve": "10Y − 2Y Spread / Short End",
    "Livello Lungo Termine (β0)": "Long-Term Level (β0)",
    "Curvatura / Gobba (β2)": "Curvature / Hump (β2)",
    "Decadimento Lambda (λ)": "Lambda Decay (λ)",
    "Punto massima curvatura": "Point of Maximum Curvature",
    "Dettaglio →": "Details →",
    "In liquidità": "In Cash",
    "Grafico 📊": "Chart 📊",
    "Disponibile": "Available",
    "Delibera Ufficiale Comitato:": "Official Council Deliberation:",
    "Rendimento Netto 2026": "2026 Net Return",
    "Capitale:": "Capital:",
    "Profit Factor & Win Rate": "Profit Factor & Win Rate",
    "Win/Loss:": "Win/Loss:",
    "Storico 7 Anni (2020-2026)": "7-Year History (2020-2026)",
    "7 / 7 Anni Vincenti": "7 / 7 Profitable Years",
    "Strategia Quantitativa: Momentum Rotazionale a 5 Titoli. Win Rate 56.2%.": "Quantitative Strategy: 5-Stock Rotational Momentum. Win Rate 56.2%.",
    "Nessun ticker attualmente suggerito dal motore. Tutte le allocazioni sono in liquidità (Cash).": "No tickers currently suggested by the engine. All allocations are in cash.",
    "Nessuna posizione aperta al momento. Il motore algoritmico è alla ricerca di setup ad alto rendimento.": "No open positions at the moment. The algorithmic engine is scanning for high-yield setups.",
    "Curva Nelson-Siegel": "Nelson-Siegel Curve",
    "Punti di Mercato (Tenor)": "Market Points (Tenor)",

    // Settings page (hardcoded Italian labels)
    "Pro · Licenza Illimitata": "Pro · Unlimited License",
    "Connesso": "Connected",
    "Transazioni Insider Rilevanti": "Significant Insider Transactions",
    "Azzera il contatore di alert": "Clear alert counter",
    "🔑 Configura la tua API Key AI (BYOK)": "🔑 Configure your AI API Key (BYOK)",
    "Filtro Sub-Second JEV": "Sub-Second Jev Filter",
    "Locale Embedded o Ufficiale API": "Local Embedded or Official API",
    "Basta solo l'API Key (Modelli Auto-Risolti)": "Only the API Key is needed (Auto-Resolved Models)",
    "Stato attuale:": "Current status:",
    "Quant Engine Locale (Gratuito)": "Local Quant Engine (Free)",
    "— la tua chiave è salvata solo localmente nel tuo browser.": "— your key is stored only locally in your browser.",
    "— inserisci la tua API Key Gemini, DeepSeek o OpenRouter per usare un LLM esterno.": "— enter your Gemini, DeepSeek or OpenRouter API Key to use an external LLM.",

    // Instrument page
    "Sintesi multi-agente quantitativa per": "Multi-agent quantitative synthesis for",
    "con contraddittorio Toro vs Orso e verdetto finale CRO": "with Bull vs. Bear adversarial debate and final CRO verdict",
    "Inizializzazione Arena TradingAgents per il titolo selezionato...": "Initializing TradingAgents Arena for the selected ticker...",
    "Posizione Portafoglio AI": "AI Portfolio Position",
    "Controllo posizioni...": "Checking positions...",
    "Verifica quote e P&L in corso...": "Checking shares and P&L...",
    "Vedi Portafoglio →": "View Portfolio →",
    "Prezzo & Volumi": "Price & Volume",
    "Apertura": "Open",
    "Massimo oggi": "Day High",
    "Minimo oggi": "Day Low",
    "Componenti di Business & Motori di Rendimento": "Business Segments & Return Drivers",
    "Caricamento componenti...": "Loading components...",
    "Caricamento componenti in corso...": "Loading components...",
    "Scomposizione del Rendimento Quantitativo": "Quantitative Return Attribution",
    "Crescita Utili Reali (EPS)": "Real Earnings Growth (EPS)",
    "Contributo fondamentale": "Fundamental contribution",
    "Espansione Multiplo (P/E)": "Multiple Expansion (P/E)",
    "Sensibilità al Ciclo Macro:": "Macro Cycle Sensitivity:",
    "Perché sta avendo questo rendimento (Analisi Istituzionale Fondamentale & Ciclica)": "Why it is performing this way (Institutional Fundamental & Cyclical Analysis)",
    "Caricamento analisi...": "Loading analysis...",
    "SOTTOVALUTATO": "UNDERVALUED",
    "SOVRAVALUTATO": "OVERVALUED",
    "IN LINEA": "FAIR VALUE",
    "FAIR VALUE": "FAIR VALUE",
    "Solida": "Solid",
    "Sana": "Healthy",
    "Cautela": "Caution",
    "Rischio": "Risk",
    "Zona Sicura": "Safe Zone",
    "Zona Grigia": "Grey Zone",
    "Zona Distress": "Distress Zone",

    // Seasonality, Pattern, SMC, OBOS, Fair Value, Financials
    "Analisi dei pattern stagionali e asimmetria probabilistica mese per mese.": "Seasonal pattern analysis and month-by-month probabilistic asymmetry.",
    "Mese corrente": "Current month",
    "Curva di Stagionalità Intradannuale": "Intra-Year Seasonality Curve",
    "Traiettoria cumulativa: Anno Corrente vs Media Storica vs Anno di Confronto & Proiezione": "Cumulative trajectory: Current Year vs Historical Average vs Comparison Year & Projection",
    "Dal 2000": "Since 2000",
    "Confronto & Proiezione:": "Comparison & Projection:",
    "Matrice Rendimenti Mensili (Anno × Mese)": "Monthly Returns Matrix (Year × Month)",
    "Caricamento matrice rendimenti...": "Loading returns matrix...",
    "Performance Media Storica per Mese": "Historical Average Performance by Month",
    "Statistiche Quantitative": "Quantitative Statistics",
    "Analisi morfologica su finestre a 21 giorni e proiezione probabilistica con modello quantitativo a 30 giorni.": "Morphological analysis on 21-day windows and probabilistic projection with a 30-day quantitative model.",
    "1. Analisi di Forma & Analoghi Storici": "1. Shape Analysis & Historical Analogs",
    "Breve Termine · Finestra 21 giorni": "Short Term · 21-Day Window",
    "Esito statistico verificatosi nel passato quando il titolo ha formato una geometria grafica identica a quella recente.": "Historical statistical outcome when the ticker formed a price geometry closely matching the recent window.",
    "Robustezza Pattern": "Pattern Robustness",
    "Campione storico": "Historical sample",
    "Similarità media": "Average similarity",
    "Esito Storico Forma (21g)": "Historical Pattern Outcome (21d)",
    "Rendimento Atteso (21g)": "Expected Return (21d)",
    "Range Bull / Bear storico": "Historical Bull / Bear range",
    "Trend di Fondo · Orizzonte 30 giorni": "Underlying Trend · 30-Day Horizon",
    "Traiettoria statistica continua estrapolata da momentum, trend primario e volatilità realizzata (Modello Drift-Vol).": "Continuous statistical trajectory extrapolated from momentum, primary trend, and realized volatility (Drift-Vol Model).",
    "Inerzia quantitativa attesa": "Expected quantitative drift",
    "Target Medio Previsto": "Projected Mean Target",
    "Proiezione media attesa": "Expected mean projection",
    "Probabilità Rialzo (30g)": "Upside Probability (30d)",
    "Modello drift-vol": "Drift-vol model",
    "Pattern corrente & proiezione": "Current pattern & projection",
    "Pattern Corrente & Proiezione Previsionale": "Current Pattern & Forecast Projection",
    "Finestre più simili": "Most similar windows",
    "Dislocazioni di liquidità istituzionali: Fair Value Gaps (FVG), Order Blocks attivi e pattern di price action a candela.": "Institutional liquidity dislocations: Fair Value Gaps (FVG), active Order Blocks, and candlestick price-action patterns.",
    "Inbalance d'acquisto": "Bullish Imbalance",
    "Inbalance di vendita": "Bearish Imbalance",
    "Zone di liquidità attive": "Active liquidity zones",
    "Caricamento struttura SMC...": "Loading SMC structure...",
    "RSI — ultimi 6 mesi": "RSI — last 6 months",
    "Seleziona i metodi da includere nella media": "Select valuation methods to include in the composite",
    "Caricamento Fair Value...": "Loading Fair Value...",
    "Trend azioni in circolazione": "Shares outstanding trend",
    "Metriche per azione (Per Share)": "Per-Share Metrics",
    "Revenue breakdown (Trend 5 anni)": "Revenue Breakdown (5-Year Trend)",
    "Caricamento segmenti di business...": "Loading business segments...",
    "Basso": "Low",
    "Medio": "Medium",
    "Alto": "High",
    "Caricamento transazioni STOCK Act del Congresso USA in corso...": "Loading US Congress STOCK Act transactions...",
    "Vendite nette 90g": "90d Net Sales",
    "Totale Form-4": "Total Form-4",
    "Insider più attivo": "Most active insider",
    "Caricamento transazioni SEC Form-4 in corso...": "Loading SEC Form-4 transactions...",
    "Riepilogo per insider": "Summary by insider",
    "Nome": "Name",
    "Dati Form-4 in caricamento...": "Loading Form-4 data...",
    "Caricamento notizie in corso...": "Loading news...",
    "Le trascrizioni ufficiali delle call societarie vengono elaborate successivamente alla diffusione dei dati trimestrali.": "Official earnings call transcripts are processed shortly after quarterly results are released.",
    "Calendario": "Calendar",
    "per le date confermate dei prossimi rilasci utili.": "for confirmed upcoming earnings release dates.",

    // Screener, Watchlist, Calendar, Rankings
    "Heatmap interattiva in stile Finviz e screener avanzato per 180+ società leader su 11 settori GICS": "Interactive Finviz-style heatmap and advanced screener covering 180+ leading companies across 11 GICS sectors",
    "Orizzonte:": "Horizon:",
    "11 Settori · 88 Società": "11 Sectors · 88 Companies",
    "Caricamento mappa di mercato in corso...": "Loading market map...",
    "Tutti i mercati": "All markets",
    "Settore": "Sector",
    "Tutti i settori": "All sectors",
    "Tutti": "All",
    "Tutte": "All",
    "Tutto": "All",
    "< 15 (Valore)": "< 15 (Value)",
    "Dividendo": "Dividend",
    "Ipervenduto (< 30)": "Oversold (< 30)",
    "Neutro (30 - 70)": "Neutral (30 - 70)",
    "Ipercomprato (> 70)": "Overbought (> 70)",
    "Cerca": "Search",
    "Risultati:": "Results:",
    "Caricamento...": "Loading...",
    "Filtri predefiniti": "Preset filters",
    "Settore & Industria": "Sector & Industry",
    "Caricamento dati screener in corso...": "Loading screener data...",
    "Strumenti monitorati · aggiornamento live": "Tracked instruments · live updates",
    "+ Nuova Watchlist": "+ New Watchlist",
    "+ Aggiungi Titolo": "+ Add Ticker",
    "Calendario Finanziario": "Financial Calendar",
    "Rilasci trimestrali societari e agenda macroeconomica globale della settimana": "Corporate quarterly earnings releases and weekly global macroeconomic agenda",
    "🌍 Macro Settimanale (CPI, NFP, Tassi)": "🌍 Weekly Macro (CPI, NFP, Rates)",
    "Finestra prossimi 60 giorni": "Next 60-day window",
    "Dettagli & Consensus": "Details & Consensus",
    "Caricamento date di rilascio in corso...": "Loading release dates...",
    "Stato del mercato": "Market status",
    "Filtra Impatto:": "Filter Impact:",
    "🔥 Solo Alto Impatto": "🔥 High Impact Only",
    "Tutti i Paesi": "All Countries",
    "Eventi Macroeconomici della Settimana": "Weekly Macroeconomic Events",
    "Caricamento eventi...": "Loading events...",
    "Ora": "Time",
    "Evento": "Event",
    "Impatto": "Impact",
    "Attuale": "Actual",
    "Previsto": "Forecast",
    "Precedente": "Previous",
    "Caricamento eventi macroeconomici in corso...": "Loading macroeconomic events...",
    "Tasso disoccupazione & payrolls USA": "US Unemployment Rate & Payrolls",
    "US CPI Inflazione (MoM/YoY)": "US CPI Inflation (MoM/YoY)",
    "BCE Decisione Tassi d'Interesse": "ECB Interest Rate Decision",
    "FOMC Decisione Tassi Fed": "FOMC Fed Rate Decision",
    "💡 Come interpretare i dati": "💡 How to interpret the data",
    "Gli eventi ad": "Events marked",
    "Alto Impatto": "High Impact",
    "(rosso) influenzano la volatilità dei mercati azionari e obbligazionari. Dati superiori al consensus su CPI o occupazione tendono a spingere i rendimenti dei titoli di Stato e rafforzare il dollaro.": "(red) directly drive equity and bond market volatility. Above-consensus CPI or employment prints typically push Treasury yields higher and strengthen the US dollar.",
    "Classifiche settoriali e ranking quantitativo per industria e paese": "Sector rankings and quantitative leaderboards by industry and country",
    "Settori": "Sectors",
    "Top Settore YTD": "Top Sector YTD",
    "Peggior Settore YTD": "Worst Sector YTD",
    "Migliore Industria YTD": "Best Industry YTD",
    "Classifica Settori": "Sector Leaderboard",
    "Caricamento classifica...": "Loading rankings...",
    "P/E Medio": "Avg P/E",
    "Caricamento dati classifica...": "Loading ranking data...",

    // Macro Cycles page
    "Cicli Economici & Regime Macro": "Economic Cycles & Macro Regime",
    "Diagnosi del ciclo economico reale e rotazione settoriale basata sui modelli di": "Real-time economic cycle diagnosis and sector rotation grounded in models from",
    "Convoca Consiglio AI su questo Regime": "Convene AI Council on this Regime",
    "Coordinata Ciclica Attuale: 285°": "Current Cycle Coordinate: 285°",
    "1. Ripresa (Reflation)": "1. Reflation",
    "PIL ↓ · Inflazione ↓": "GDP ↓ · Inflation ↓",
    "Obbligazioni": "Bonds",
    "2. Espansione (Recovery)": "2. Recovery",
    "PIL ↑ · Inflazione ↔": "GDP ↑ · Inflation ↔",
    "Crescita sopra il trend. Sovraperformano:": "Above-trend growth. Outperformers:",
    "Liquidità": "Cash",
    "3. Fine Ciclo (Late Cycle · OGGI)": "3. Late Cycle · NOW",
    "FASE ATTUALE": "CURRENT PHASE",
    "Disinversione della curva dei rendimenti e avvio del ciclo di tagli Fed. Sovraperformano:": "Yield curve un-inversion and onset of Fed easing cycle. Outperformers:",
    "Oro": "Gold",
    "Nota metodologica:": "Methodology note:",
    "La classificazione è calcolata in tempo reale incrociando lo spread della curva": "Classification is computed in real time by combining the yield-curve spread",
    ", la derivata dell'inflazione": ", inflation trajectory",
    "e il ciclo di politica monetaria dei tassi effettivi della Federal Reserve.": "and the Federal Reserve effective policy rate cycle.",
    "Fondamenti della Letteratura Economica": "Foundations in Economic Literature",
    "Curva Rendimenti (10Y - 2Y)": "Yield Curve (10Y - 2Y)",
    "Disinversione attiva": "Active un-inversion",
    "Re-Steepening (Disinversione)": "Re-Steepening (Un-inversion)",
    "Inflazione CPI (YoY)": "CPI Inflation (YoY)",
    "Disinflazione": "Disinflation",
    "Disinflazione Ordinata": "Orderly Disinflation",
    "Ciclo Tagli": "Easing Cycle",
    "Fed Funds & Politica Monetaria": "Fed Funds & Monetary Policy",
    "Pivot Accomodante (Taglio Tassi)": "Dovish Pivot (Rate Cuts)",
    "Disoccupazione & Lavoro (UNRATE)": "Unemployment & Labor (UNRATE)",
    "Raffreddamento Controllato": "Controlled Cooling",
    "Matrice Rotazione Settoriale & Performance nel Ciclo (Fidelity Model)": "Sector Rotation Matrix & Cycle Performance (Fidelity Model)",
    "11 Settori GICS · Posizionamento Tattico Consigliato": "11 GICS Sectors · Recommended Tactical Positioning",
    "Excess Return Storico": "Historical Excess Return",
    "Razionale dalla Letteratura Economica": "Economic Literature Rationale",
    "Caricamento matrice di rotazione settoriale...": "Loading sector rotation matrix...",
    "Correlazioni Cross-Asset nel Regime Attuale": "Cross-Asset Correlations in Current Regime",
    "Rendimento Atteso": "Expected Return",
    "Verdetto": "Verdict",
    "Caricamento correlazioni...": "Loading correlations...",
    "Idee d'Investimento & Allocazione Tattica dalla Letteratura": "Investment Ideas & Tactical Allocation from Literature",
    "Caricamento idee di allocazione...": "Loading allocation ideas...",
    "Sovrapesare": "Overweight",
    "Neutrale": "Neutral",
    "Sottopesare": "Underweight",

    // Standalone Analysis, News, Insider, Political, Transcripts, Achievements
    "Rendimento medio mensile e matrice stagionale storica su 10 anni": "Average monthly return and 10-year historical seasonality matrix",
    "Win rate storico": "Historical win rate",
    "Performance Media Storica & Win Rate per Mese": "Historical Average Performance & Win Rate by Month",
    "Bilancio, conto economico e cash flow · 5 esercizi": "Balance sheet, income statement & cash flow · 5 fiscal years",
    "Feed notizie con analisi di sentiment automatica": "News feed with automated sentiment analysis",
    "Notizie oggi": "News today",
    "vs media": "vs avg",
    "Volatilità news": "News volatility",
    "Prossimo evento": "Next event",
    "Ultimi 90 giorni": "Last 90 days",
    "Ultimo insider": "Latest insider",
    "Nome dirigente": "Executive name",
    "Flusso netto": "Net flow",
    "Tracciamento disclosure certificate STOCK Act (Form PTR) del Congresso e Senato USA con focus Nancy Pelosi e benchmark NANC/KRUZ": "Certified US House & Senate STOCK Act (Form PTR) disclosure tracker featuring Nancy Pelosi and NANC/KRUZ benchmarks",
    "Tutti i Membri": "All Members",
    "Volume Tracciato Stimato": "Estimated Tracked Volume",
    "Win Rate Acquisti Capitol": "Capitol Buys Win Rate",
    "+48.6% rendimento medio stimato": "+48.6% estimated average return",
    "Opzioni Call con leva & azioni": "Leveraged call options & equities",
    "Portafoglio Attivo: Nancy Pelosi / Capitol Tracker": "Active Portfolio: Nancy Pelosi / Capitol Tracker",
    "Paper Trading Reale": "Live Paper Trading",
    "Apri Portafoglio Pelosi in Paper Trading →": "Open Pelosi Portfolio in Paper Trading →",
    "Membro del Congresso": "Member of Congress",
    "Tipo Operazione": "Transaction Type",
    "Rendimento Stimato": "Estimated Return",
    "Filing / Dettagli": "Filing / Details",
    "Caricamento transazioni politiche in corso...": "Loading congressional trades...",
    "Trascrizioni ufficiali delle call societarie trimestrali": "Official quarterly earnings call transcripts",
    "Le trascrizioni integrali delle conference call con gli analisti vengono elaborate al termine di ciascuna presentazione trimestrale.": "Full analyst conference call transcripts are processed after each quarterly earnings presentation.",
    "per le date confermate dei prossimi rilasci utili delle società monitorate.": "for confirmed upcoming earnings dates of tracked companies.",
    "I tuoi badge e riconoscimenti nel terminale": "Your terminal badges and milestones",
    "Accesso Insider": "Insider Access",

    // AI Portfolio page
    "Portafogli autonomi con comitato multi-agente (Macro, Quant, Fondamentale) e filtri System-1 Jev": "Autonomous portfolios powered by a multi-agent council (Macro, Quant, Fundamental) and System-1 Jev filters",
    "+ Nuovo Portafoglio": "+ New Portfolio",
    "Nuovo Ordine": "New Order",
    "Convoca Consiglio AI": "Convene AI Council",
    "Portafogli AI in Modalità Sola Visualizzazione (Versione Gratuita)": "AI Portfolios in Read-Only Mode (Free Edition)",
    "Puoi consultare liberamente performance, equity curve, posizioni aperte e storico trade. La creazione di portafogli, l'invio di ordini e l'avvio del Consiglio AI sono riservati al piano Pro.": "You can freely inspect performance, equity curves, open positions, and trade history. Creating portfolios, submitting orders, and convening the AI Council require a Pro access key.",
    "🔑 Sblocca con Chiave Pro": "🔑 Unlock with Pro Key",
    "✨ Richiedi Accesso Pro": "✨ Request Pro Access",
    "Regime Macro Attivo:": "Active Macro Regime:",
    "Curva Re-Steepening": "Re-Steepening Curve",
    "Il Consiglio AI (Dalio, Buffett, Simons, Musk) calcola pesi e stop-loss allineati ai modelli di Merrill Lynch & Bridgewater.": "The AI Council (Dalio, Buffett, Simons, Musk) computes weights and stop-losses aligned with Merrill Lynch & Bridgewater models.",
    "Valore Totale Equity": "Total Equity Value",
    "Capitale Virtuale Attivo": "Active Virtual Capital",
    "P&L Totale": "Total P&L",
    "0.00% dal via": "0.00% since inception",
    "Liquidità Disponibile": "Available Cash",
    "Posizioni Aperte": "Open Positions",
    "In attesa prima delibera": "Awaiting first deliberation",
    "Metriche di Rendimento & Rischio · Performance & Risk Metrics": "Performance & Risk Metrics",
    "Statistiche quantitative calcolate sullo storico esecuzioni del portafoglio": "Quantitative statistics computed over the portfolio's execution history",
    "Tasso di Successo / Win Rate": "Win Rate",
    "Grafici Portafoglio & Dinamica di Liquidità · Portfolio & Cash Dynamics": "Portfolio & Cash Dynamics",
    "📈 Curva Patrimoniale / Equity Curve": "📈 Equity Curve",
    "💧 Liquidità vs Investito / Cash Dynamics": "💧 Cash vs Invested Dynamics",
    "Capitale Iniziale:": "Initial Capital:",
    "Patrimonio Corrente:": "Current Equity:",
    "Rendimento Totale:": "Total Return:",
    "Liquidità Disponibile:": "Available Cash:",
    "Posizioni di Portafoglio": "Portfolio Positions",
    "0 Titoli": "0 Holdings",
    "Mark-to-market in tempo reale": "Real-time mark-to-market",
    "Quantità": "Quantity",
    "Prezzo Live": "Live Price",
    "Nessuna posizione aperta. Clicca su": "No open positions. Click",
    "per avviare la scansione quantitativa o inserisci un ordine manuale.": "to start the quantitative scan or submit a manual order.",
    "Cronologia Operazioni Chiuse · Closed Trades History": "Closed Trades History",
    "Registro completo delle uscite con calcolo P&L, giorni di detenzione e snapshot grafico": "Complete log of closed trades with P&L, holding days, and chart snapshots",
    "Uscita / Exit": "Exit",
    "Prezzo In": "Entry Price",
    "Prezzo Out": "Exit Price",
    "P&L Netto ($)": "Net P&L ($)",
    "Motivo Uscita / Reason": "Exit Reason",
    "Grafico / Chart": "Chart",
    "Nessuna operazione chiusa registrata. Le posizioni liquidate appariranno automaticamente con statistiche e ROI.": "No closed trades recorded yet. Liquidated positions will automatically appear here with statistics and ROI.",
    "Storico Esecuzioni & Trade": "Execution & Trade History",
    "0 Eseguiti": "0 Filled",
    "Data/Ora": "Date / Time",
    "Tipo": "Type",
    "Q.tà": "Qty",
    "Totale": "Total",
    "Nessuna transazione registrata finora.": "No transactions recorded yet.",
    "Verbale del Consiglio AI": "AI Council Minutes",
    "Nessuna deliberazione salvata per questo portafoglio.": "No deliberation saved for this portfolio yet.",
    "per avviare il processo di analisi e screening multi-modello.": "to start multi-model analysis and screening.",
    "Vincoli di Rischio & Architettura": "Risk Constraints & Architecture",
    "Archetipo Strategia": "Strategy Archetype",
    "Esecuzione Ordini": "Order Execution",
    "Jev Screener Attivo": "Active Jev Screener",
    "Max Esposizione per Titolo": "Max Single-Asset Exposure",
    "Liquidità Minima Obbligatoria": "Minimum Cash Reserve",
    ": Ogni operazione rispetta rigidamente i vincoli di capital preservation e calcola stop loss e target coerenti con la volatilità storica (ATR).": ": Every trade strictly enforces capital preservation rules and sizes stop-loss and target levels using historical volatility (ATR).",

    // FIRE & ETF Planner
    "PAC Reale · Monte Carlo": "Real DCA · Monte Carlo",
    "Cerca ETF (nome, ticker o ISIN), analizza composizione e TER, crea portafogli e simula il rendimento reale al netto di costi, imposta di bollo e inflazione.": "Search ETFs (name, ticker, or ISIN), analyze holdings and TER, build portfolios, and simulate real inflation-adjusted returns net of fees and taxes.",
    "💾 Salva": "💾 Save",
    "➕ Salva con Nome": "➕ Save As",
    "🚀 Simula Portafoglio FIRE": "🚀 Run FIRE Simulation",
    "🔍 Ricerca ETF & Schede JustETF": "🔍 ETF Search & Fact Sheets",
    "Ticker, Nome o ISIN": "Ticker, Name, or ISIN",
    "🧩 Composizione Portafoglio ETF": "🧩 ETF Portfolio Allocation",
    "Totale: 100.0%": "Total: 100.0%",
    "CAGR Atteso": "Expected CAGR",
    "Volatilità Annua": "Annual Volatility",
    "🔬 Look-Through Portafoglio (Esposizione Aggregata)": "🔬 Portfolio Look-Through (Aggregate Exposure)",
    "Top Titoli": "Top Holdings",
    "⚙️ Parametri PAC, Costi, Inflazione & Obiettivo FIRE": "⚙️ DCA Parameters, Costs, Inflation & FIRE Target",
    "Target FIRE Reale Stimato:": "Estimated Real FIRE Target:",
    "1. Quanto Investi (Capitale & Rate)": "1. Contributions (Capital & DCA)",
    "Capitale Iniziale (€)": "Initial Capital (€)",
    "Rata Mensile (€/mese)": "Monthly Contribution (€/mo)",
    "Anni di Investimento": "Investment Horizon (Years)",
    "Età Attuale (opzionale)": "Current Age (optional)",
    "2. Costi ETF, Inflazione & Tasse": "2. ETF Fees, Inflation & Taxes",
    "Fonte Inflazione": "Inflation Source",
    "Storica Reale CPI 20A": "Real Historical CPI 20Y",
    "Storica Reale CPI 10A": "Real Historical CPI 10Y",
    "Inflazione Annua (%)": "Annual Inflation (%)",
    "Imposta di Bollo Annua": "Annual Wealth / Stamp Tax",
    "12.5% (Titoli Stato WL)": "12.5% (Whitelisted Gov Bonds)",
    "0% (Lordo / Tax-Free)": "0% (Gross / Tax-Free)",
    "3. Rendimento ETF & Obiettivo FIRE": "3. ETF Return & FIRE Goal",
    "Storico Rendimento ETF": "Historical ETF Return",
    "Media Ultimi 5 Anni ETF": "Last 5-Year ETF Average",
    "Media Ultimi 10 Anni ETF": "Last 10-Year ETF Average",
    "Media Ultimi 15 Anni ETF": "Last 15-Year ETF Average",
    "Media Ultimi 20 Anni ETF": "Last 20-Year ETF Average",
    "Tutto lo Storico ETF (Max)": "Full ETF History (Max)",
    "Stima Prudente L/T": "Conservative Long-Term Estimate",
    "📊 Dati storici reali ETF caricati automaticamente": "📊 Real historical ETF data loaded automatically",
    "Rendimento Annuo Lordo (%)": "Gross Annual Return (%)",
    "Volatilità Annua ETF (%)": "Annual ETF Volatility (%)",
    "Spese Mensili Target (€/mese)": "Target Monthly Expenses (€/mo)",
    "Prelievo Annuo FIRE (SWR %)": "Annual Safe Withdrawal Rate (SWR %)",
    "Anni di Decumulo Post-FIRE": "Post-FIRE Decumulation Years",
    "🚀 Calcola Tutte le Simulazioni": "🚀 Run All Simulations",
    "Patrimonio Reale Finale": "Final Real Net Worth",
    "Potere d'acquisto di oggi": "Today's purchasing power",
    "Patrimonio Nominale Netto": "Final Nominal Net Worth",
    "Versato totale: --": "Total contributed: --",
    "Rendita Mensile FIRE (Reale)": "Monthly FIRE Income (Real)",
    "Probabilità Monte Carlo": "Monte Carlo Success Rate",
    "Sopravvivenza decumulo": "Decumulation survival",
    "Impatto Costi (Fee Drag)": "Fee & Tax Drag",
    "📊 Simulazioni Multi-Scenario & Analisi Reale": "📊 Multi-Scenario Simulations & Real Analysis",
    "📈 Reale vs Nominale": "📈 Real vs Nominal",
    "⏮️ Backtest PAC Storico": "⏮️ Historical DCA Backtest",
    "🏖️ Decumulo Post-FIRE": "🏖️ Post-FIRE Decumulation",
    "Distribuzione Capitale Finale Reale (1.000 Scenari Monte Carlo)": "Final Real Wealth Distribution (1,000 Monte Carlo Scenarios)",
    "🧭 Matrice Scenari & Stress Test": "🧭 Scenario & Stress-Test Matrix",
    "Reale Finale": "Final Real",
    "Nominale": "Nominal",
    "📅 Tabella Dettagliata Anno per Anno": "📅 Detailed Year-by-Year Schedule",
    "Accumulo netto, potere d'acquisto e costi cumulati": "Net accumulation, purchasing power, and cumulative costs",
    "Nominale Netto": "Net Nominal",
    "Reale Oggi": "Real Today",
    "Reale Post-Tasse": "Real After-Tax",
    "Anno": "Year",
    "Età": "Age",
    "Versato": "Contributed",
    "Costi Cum.": "Cum. Costs",
    "Pessimistico": "Pessimistic",
    "Mediano": "Median",
    "Ottimistico": "Optimistic",

    // Settings, Modals, GDPR, Admin
    "Notifiche & Segnali": "Notifications & Signals",
    "Alert Movimenti di Prezzo": "Price Movement Alerts",
    "Notifica variazioni intraday > ±3%": "Alert on intraday moves > ±3%",
    "Eventi Macro & FOMC": "Macro & FOMC Events",
    "Avvisi su tassi Fed, CPI e rilascio NFP": "Alerts on Fed rates, CPI, and NFP releases",
    "Acquisti o vendite da C-Level > $1M": "C-Suite buys or sells > $1M",
    "Campanella Notifiche Header": "Header Notification Bell",
    "Azzera notifiche": "Clear notifications",
    "Intelligenza Artificiale & Consiglio Advisor": "Artificial Intelligence & Advisory Council",
    "Ogni utente può inserire la propria API Key personale (Google Gemini, DeepSeek, OpenRouter o Ollama locale) salvata esclusivamente nel proprio browser (BYOK). Senza chiave viene usato gratuitamente il Quant Engine deterministico locale.": "Every user can bring their own personal API key (Google Gemini, DeepSeek, or OpenRouter) stored exclusively in their browser (BYOK). Without a key, the local deterministic Quant Engine runs for free.",
    "Membri Consiglio": "Council Members",
    "Personalizzabili con API Dedicate": "Customizable with Dedicated APIs",
    "Regola Chiavi API": "API Key Policy",
    "Privacy & Diritto all'Oblio (GDPR UE 2016/679)": "Privacy & Right to Erasure (EU GDPR 2016/679)",
    "In conformità al Regolamento Generale sulla Protezione dei Dati (GDPR), hai il pieno controllo sulle tue informazioni. Puoi cancellare istantaneamente il tuo profilo, la tua chiave d'accesso e revocare tutte le sessioni attive su questo server.": "Under the General Data Protection Regulation (GDPR), you have full control over your data. You can immediately delete your profile, deactivate your access key, and revoke all active sessions on this server.",
    "Cancellazione definitiva dell'Account e dei Dati Personali": "Permanent Deletion of Account & Personal Data",
    "Revoca la sessione, disattiva la chiave e rimuove ogni informazione dai nostri database locali. L'operazione è immediata e irreversibile.": "Revokes your session, deactivates your key, and removes all records from our local databases. This action is immediate and irreversible.",
    "Elimina il mio Account e i Dati": "Delete My Account & Data",
    "Configurazione Comitato AI & Jev": "AI Council & Jev Configuration",
    "Membri del consiglio con API separate, profili strategici e filtro Jev System-1": "Council members with separate APIs, strategy profiles, and System-1 Jev filter",
    "Screening probabilistico ad alta frequenza sull'universo di mercato prima della delibera": "High-frequency probabilistic market-universe screening before council deliberation",
    "Attivo": "Active",
    "Modalità Jev System-1": "Jev System-1 Mode",
    "⚡ JEV Embedded (Regole Quantitative Determistiche · Offline)": "⚡ JEV Embedded (Deterministic Quantitative Rules · Offline)",
    "🏛️ Membri del Comitato di Investimento": "🏛️ Investment Council Members",
    "Ogni membro ha la propria personalità, punti di forza, modello e chiave API dedicata": "Each member has its own persona, strengths, model, and dedicated API key",
    "+ Aggiungi Membro": "+ Add Member",
    "Basta inserire solo la Chiave API:": "Just enter your API Key:",
    "Universo di Analisi del Mercato": "Market Analysis Universe",
    "⚡ Lake Blue-Chips (190 Titoli ad alta liquidità)": "⚡ Lake Blue-Chips (190 High-Liquidity Stocks)",
    "🎯 Solo Watchlist Personale (10 Titoli)": "🎯 Personal Watchlist Only (10 Stocks)",
    "Advisory (Consigli con conferma manuale)": "Advisory (Recommendations with manual confirmation)",
    "Auto-Pilot (Investimento 100% autonomo)": "Auto-Pilot (100% autonomous execution)",
    "Max Allocazione per Trade (%)": "Max Allocation per Trade (%)",
    "Liquidità Minima Protetta (%)": "Minimum Protected Cash (%)",
    "Tutte le API key rimangono salvate al sicuro localmente in DuckDB/SQLite.": "All API keys remain stored safely locally in DuckDB/SQLite.",
    "Annulla": "Cancel",
    "Salva": "Save",
    "Salva Configurazione": "Save Configuration",
    "💾 Salva Configurazione": "💾 Save Configuration",
    "Inserisci Ordine di Portafoglio": "Place Portfolio Order",
    "Esecuzione reale in paper trading & tracking posizione": "Paper-trading execution & live position tracking",
    "Portafoglio di Destinazione": "Target Portfolio",
    "Liquidità disponibile:": "Available cash:",
    "0 quote": "0 shares",
    "(Cerca per ticker o nome azienda)": "(Search by ticker or company name)",
    "ricerca...": "searching...",
    "Tipo Ordine": "Order Side",
    "Numero Quote (Azioni)": "Number of Shares",
    "Prezzo Unitario ($)": "Unit Price ($)",
    "Prezzo di mercato": "Market price",
    "Controvalore Operazione Stimato:": "Estimated Order Value:",
    "Liquidità residua stimata:": "Estimated Remaining Cash:",
    "Invia Ordine": "Submit Order",
    "Assistente Quantitativo & Ricerca di Mercato": "Quantitative Assistant & Market Research",
    "📊 Analisi Tecnica": "📊 Technical Analysis",
    "🗓️ Stagionalità": "🗓️ Seasonality",
    "Invia": "Send",
    "Aggiungi Titolo alla Watchlist": "Add Ticker to Watchlist",
    "Digita il simbolo del ticker o dell'indice da monitorare nella tua watchlist personale:": "Enter the ticker or index symbol to track in your personal watchlist:",
    "+ Aggiungi": "+ Add",
    "Crea Nuova Watchlist": "Create New Watchlist",
    "Nome Watchlist": "Watchlist Name",
    "Titoli Iniziali (opzionale, separati da virgola o spazio)": "Initial Tickers (optional, comma or space separated)",
    "Crea Watchlist": "Create Watchlist",
    "Crea Nuovo Portafoglio AI": "Create New AI Portfolio",
    "Nome Portafoglio": "Portfolio Name",
    "Archetipo / Strategia": "Archetype / Strategy",
    "Capitale Iniziale ($)": "Initial Capital ($)",
    "Descrizione / Obiettivo": "Description / Objective",
    "Crea Portafoglio": "Create Portfolio",
    "Salvata solo nel tuo browser (localStorage). Nessuna chiave condivisa col server.": "Stored only in your browser (localStorage). Never shared with the server.",
    "Quant Engine Locale (Gratuito · Nessuna API Key)": "Local Quant Engine (Free · No API Key)",
    "Modello (opzionale)": "Model (optional)",
    "⚡ Testa Chiave": "⚡ Test Key",
    "Rimuovi": "Remove",
    "Salva nel Browser": "Save in Browser",
    "✨ Sblocca WorldFin Pro (Portafogli AI)": "✨ Unlock WorldFin Pro (AI Portfolios)",
    "Inserisci la tua email per richiedere una chiave di accesso Pro e sbloccare la creazione di portafogli AI, ordini simulati e Consiglio multi-agente.": "Enter your email to request a Pro access key and unlock AI portfolio creation, simulated orders, and the multi-agent Council.",
    "Richiedi Chiave Pro →": "Request Pro Key →",
    "Chiudi / Close": "Close",
    "Chiudi": "Close",
    "Gestione iscritti waitlist e chiavi d'accesso per gli utenti": "Manage waitlist signups and user access keys",
    "🔑 Chiavi d'Accesso Invito (": "🔑 Invite Access Keys (",
    "✉️ Notifiche Registrazioni": "✉️ Signup Notifications",
    "Lista completa degli utenti in attesa di invito:": "Full list of users waiting for an invite:",
    "📥 Esporta CSV per Email Marketing": "📥 Export Waitlist CSV",
    "Profilo": "Profile",
    "Caricamento iscritti...": "Loading subscribers...",
    "+ Crea Nuova Chiave d'Accesso": "+ Create New Access Key",
    "Utilizzi Massimi": "Max Uses",
    "5 Utilizzi": "5 Uses",
    "10 Utilizzi": "10 Uses",
    "25 Utilizzi": "25 Uses",
    "Genera Chiave": "Generate Key",
    "Chiave": "Key",
    "Utilizzi": "Uses",
    "Stato": "Status",
    "Caricamento chiavi...": "Loading keys...",
    "Notifiche Automatiche Email": "Automated Email Notifications",
    "Ricevi un avviso istantaneo nella tua casella di posta ogni volta che un visitatore si iscrive alla lista d'attesa di WorldFin.": "Receive an instant email alert whenever a visitor joins the WorldFin waitlist.",
    "Invia notifiche via SMTP al tuo indirizzo email": "Send SMTP email alerts to your inbox",
    "Email su cui ricevere l'avviso:": "Notification recipient email:",
    "Google App Password (Password per le App):": "Google App Password:",
    "📨 Invia Email di Test": "📨 Send Test Email"
  };

  // Ordered regex rules for dynamic / parameterized Italian strings (from backend & JS renderers)
  var PATTERNS = [
    [
      /Mercato in fase di consolidamento:\s*S&P 500 vicino alla media a 125gg,\s*VIX stabile a ([\d.,]+),\s*ampiezza titoli equilibrata \(([\d.,]+)% sopra SMA 50\)\./g,
      "Market in consolidation phase: S&P 500 near its 125-DMA, VIX steady at $1, balanced breadth ($2% above 50-DMA)."
    ],
    [
      /Forte impostazione rialzista:\s*il ([\d.,]+)% dei titoli quota sopra la SMA a 50gg,\s*l'S&P 500 estende il momentum sopra la media a 125gg e la volatilità resta controllata \(VIX a ([\d.,]+)\)\./g,
      "Strong bullish setup: $1% of stocks trade above 50-DMA, S&P 500 extends momentum above 125-DMA, volatility contained (VIX at $2)."
    ],
    [
      /Fase di Paura \(Fear & Greed CNN a ([\d.,]+)\/100\):\s*ampiezza compressa sul NYSE e cautela sui massimi storici,\s*con VIX a ([\d.,]+) e flussi orientati alla gestione del rischio\./g,
      "Fear phase (CNN Fear & Greed at $1/100): compressed NYSE breadth and caution near highs, VIX at $2 with defensive risk-management flows."
    ],
    [
      /Pressione ribassista:\s*ampiezza debole con solo il ([\d.,]+)% dei titoli sopra la SMA 50,\s*volatilità elevata \(VIX a ([\d.,]+)\) e deflussi difensivi verso Treasury\./g,
      "Bearish pressure: weak breadth with only $1% of stocks above 50-DMA, elevated volatility (VIX at $2), and defensive Treasury inflows."
    ],
    [/\bvolatilità sotto controllo\b/gi, "volatility under control"],
    [/\bvolatilità elevata\b/gi, "elevated volatility"],
    [/\bvs ieri\b/gi, "vs yesterday"],
    [/\bUltimo controllo:\s*/g, "Last check: "],
    [/\bProssimo check:\s*/g, "Next check: "],
    [/\bUltimo aggiornamento:\s*/g, "Last updated: "],
    [/\bRotazione:\s*/g, "Rotation: "],
    [/\bVersato totale:\s*/g, "Total contributed: "],
    [/\bAnnuale\s+(\$[\d.,]+)/g, "Annual $1"],
    [/\bSu (\d+) notizie\b/g, "Across $1 articles"],
    [/\b(\d+)\s+nuove\b/g, "$1 new"],
    [/\b(\d+)\s+Titoli\b/g, "$1 Assets"],
    [/\b(\d+)\s+Eseguiti\b/g, "$1 Filled"],
    [/\b(\d+)\s+Settori\s*·\s*(\d+)\s+Società\b/g, "$1 Sectors · $2 Companies"],
    [/\b(\d+)\s+giorni\b/g, "$1 days"],
    [/\b(\d+)\s+anni\b/g, "$1 years"],
    [/\b(\d+)\s+mesi\b/g, "$1 months"],
    [/\bTutte \/ All \(/g, "All ("],
    [/\bTicker Consigliati\b/g, "Recommended Tickers"],
    [/\bPosizioni Aperte\b/g, "Open Positions"],
    [/\bCronologia & Grafici\b/g, "History & Charts"],
    [/\bDelibera & Statistiche\b/g, "Deliberation & Stats"],
    [/\bPortafoglio AI\b/g, "AI Portfolio"],
    [/\bSistema Autonomo\b/g, "Autonomous System"],
    [/\bAlgoritmo System-1 Jev\b/g, "System-1 Jev Algorithm"],
    [/\bNeutro \/ Consolidamento\b/g, "Neutral / Consolidation"],
    [/\bBearish \/ Prudenza\b/g, "Bearish / Caution"],
    [/\bPaura Estrema\b/g, "Extreme Fear"],
    [/\bAvidità Estrema\b/g, "Extreme Greed"],
    [/\bAvidità\b/g, "Greed"],
    [/\bPaura\b/g, "Fear"],
    [/\bNeutro\b/g, "Neutral"],
    [/\bFase (\d+): Rallentamento & Disinflazione\b/g, "Phase $1: Slowdown & Disinflation"],
    // Paper-portfolio notes stored in Italian inside lake/paper_portfolio.db
    [/\bIngresso:\s*/g, "Entry: "],
    [/\bRendimento:\s*/g, "Return: "],
    [/\bStop a\b/g, "Stop at"],
    [/\bAggiornato al\s*/g, "Updated on "],
    [/\bPronto \((\d+) Ticker\)/g, "Ready ($1 Tickers)"],
    [/\bBYOK attivo \(/g, "BYOK active ("],
    [/\bSOTTOVALUTATO\b/g, "UNDERVALUED"],
    [/\bSOVRAVALUTATO\b/g, "OVERVALUED"],
    [/\bSovrapesare\b/g, "Overweight"],
    [/\bSottopesare\b/g, "Underweight"],
    [/\bNeutrale\b/g, "Neutral"],
    [/\bRialzista\b/g, "Bullish"],
    [/\bRibassista\b/g, "Bearish"],
    [/\bIpercomprato\b/g, "Overbought"],
    [/\bIpervenduto\b/g, "Oversold"],
    [/\bCaricamento\b/g, "Loading"],
    [/\bNessun dato disponibile\b/gi, "No data available"],
    [/\bNon disponibile\b/gi, "Unavailable"],
    [/\bTrend a 30gg rialzista\b/g, "30d bullish trend"],
    [/\bTrend a 30gg ribassista\b/g, "30d bearish trend"],
    [/\bTrend di medio periodo rialzista confermato\b/g, "Confirmed medium-term bullish trend"],
    [/\bForte stagionalità storica favorevole\b/g, "Strong favorable historical seasonality"],
    [/\bSconto marcato su Fair Value\b/g, "Significant discount to Fair Value"],
    [/\bSopravvalutato rispetto al Fair Value DCF\b/g, "Overvalued relative to DCF Fair Value"],
    [/\bMargine di sicurezza DCF favorevole\b/g, "Favorable DCF margin of safety"],
    [/\bProfilo bilanciato rischio\/rendimento\b/g, "Balanced risk/reward profile"],
    [/\bStato neutro\b/g, "Neutral state"],
    [/\bRSI in zona di spinta favorevole\b/g, "RSI in constructive momentum zone"],
    [/\bRSI in ipercomprato\b/g, "RSI overbought"],
    [/\bPosizioni reali allocate\b/g, "Active positions allocated"],
    [/\bcon capitale di\b/g, "with capital of"],
    [/\be valore attuale di\b/g, "and current value of"]
  ];

  var SKIP_TAGS = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1, CODE: 1, PRE: 1 };
  var origTextMap = new WeakMap();
  var origAttrMap = new WeakMap();
  var _isApplying = false;
  var _rafPending = false;

  function _translateString(raw) {
    if (!raw) return raw;
    var lead = raw.match(/^\s*/)[0];
    var trail = raw.match(/\s*$/)[0];
    var core = raw.trim();
    if (!core || /^[\d\s.,%$€£+\-/:·•()[\]—–→←↑↓↔|]+$/.test(core)) return raw;

    // Normalize internal whitespace only for lookup
    var norm = core.replace(/\s+/g, " ");
    if (EXACT[norm] !== undefined) {
      return lead + EXACT[norm] + trail;
    }

    var out = norm;
    for (var i = 0; i < PATTERNS.length; i++) {
      out = out.replace(PATTERNS[i][0], PATTERNS[i][1]);
    }
    if (out !== norm) {
      return lead + out + trail;
    }
    return raw;
  }

  function _processNode(root, toEnglish) {
    if (!root) return;
    // Skip landing gate which already has its own LANDING_I18N engine
    if (root.id === "wf-gatekeeper") return;

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var node;
    while ((node = walker.nextNode())) {
      var p = node.parentElement;
      if (!p || SKIP_TAGS[p.tagName]) continue;
      if (p.closest && p.closest("#wf-gatekeeper")) continue;
      // Leave elements managed explicitly by data-i18n alone when restoring/translating
      if (p.hasAttribute && p.hasAttribute("data-i18n")) continue;

      var cur = node.nodeValue;
      if (!cur || !cur.trim()) continue;

      if (!origTextMap.has(node)) {
        origTextMap.set(node, cur);
      }

      if (toEnglish) {
        // Check if dynamic JS replaced the node value with fresh Italian text
        var orig = origTextMap.get(node);
        var translated = _translateString(cur);
        if (translated !== cur) {
          origTextMap.set(node, cur);
          node.nodeValue = translated;
        } else if (orig && orig !== cur) {
          var tOrig = _translateString(orig);
          if (tOrig !== orig && tOrig !== cur) {
            node.nodeValue = tOrig;
          }
        }
      } else {
        var saved = origTextMap.get(node);
        if (saved !== undefined && saved !== cur) {
          node.nodeValue = saved;
        }
      }
    }

    // Translate title, data-tip, and placeholder attributes (outside data-i18n-*)
    var elems = root.querySelectorAll ? root.querySelectorAll("[title],[data-tip],[placeholder]") : [];
    for (var j = 0; j < elems.length; j++) {
      var el = elems[j];
      if (el.closest && el.closest("#wf-gatekeeper")) continue;
      var savedAttrs = origAttrMap.get(el) || {};
      var attrs = ["title", "data-tip", "placeholder"];
      for (var k = 0; k < attrs.length; k++) {
        var a = attrs[k];
        if (!el.hasAttribute(a)) continue;
        if (a === "placeholder" && el.hasAttribute("data-i18n-placeholder")) continue;
        if (a === "data-tip" && el.hasAttribute("data-i18n-tip")) continue;
        var val = el.getAttribute(a);
        if (!val) continue;
        if (savedAttrs[a] === undefined) {
          savedAttrs[a] = val;
          origAttrMap.set(el, savedAttrs);
        }
        if (toEnglish) {
          var tv = _translateString(val);
          if (tv !== val) {
            savedAttrs[a] = val;
            el.setAttribute(a, tv);
          }
        } else if (savedAttrs[a] !== undefined && savedAttrs[a] !== val) {
          el.setAttribute(a, savedAttrs[a]);
        }
      }
    }
  }

  function applyDomTranslation(lang) {
    if (_isApplying) return;
    _isApplying = true;
    try {
      var code = (lang || window.__currentLang || localStorage.getItem("wf_lang") || "EN").toUpperCase();
      var toEnglish = code !== "IT";
      if (document.body) {
        _processNode(document.body, toEnglish);
      }
    } finally {
      _isApplying = false;
    }
  }

  window.__wfApplyDomTranslation = applyDomTranslation;
  window.__wfTranslateText = function (s) {
    var code = (window.__currentLang || localStorage.getItem("wf_lang") || "EN").toUpperCase();
    return code === "IT" ? s : _translateString(s);
  };

  // Debounced MutationObserver keeps async API / JS rendered cards translated in EN
  function _startObserver() {
    if (!document.body || typeof MutationObserver === "undefined") return;
    var observer = new MutationObserver(function () {
      if (_isApplying) return;
      var code = (window.__currentLang || localStorage.getItem("wf_lang") || "EN").toUpperCase();
      if (code === "IT") return;
      if (_rafPending) return;
      _rafPending = true;
      requestAnimationFrame(function () {
        _rafPending = false;
        applyDomTranslation(code);
      });
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      _startObserver();
      applyDomTranslation();
    });
  } else {
    _startObserver();
    applyDomTranslation();
  }
})();
