"""
Central catalog of every FRED series the monitor tracks.

Each entry is the single source of truth for: the FRED ID, a human label,
the theme tab it belongs to, the unit, and how its headline change should be
read (percent change vs. level change vs. already-a-rate).

Adding a new metric = adding one row here. Nothing else needs to change.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Series:
    fred_id: str          # FRED series identifier
    label: str            # human-readable name
    theme: str            # which dashboard tab
    units: str            # display units for the axis
    # how to compute the headline number shown next to the chart:
    #   "pct"   -> year-over-year % change (for index levels: CPI, PCE, payroll counts)
    #   "level" -> latest level, change shown as level delta (for rates/spreads)
    transform: str
    # frequency hint, used only for labeling ("Monthly", "Quarterly", "Weekly", "Daily")
    freq: str
    # one-line plain-English description of what the metric tells you
    blurb: str


CATALOG = [
    # ---------------- INFLATION ----------------
    Series("CPIAUCSL", "Headline CPI", "Inflation", "Index 1982-84=100", "pct", "Monthly",
           "Consumer prices for all items. The number people mean by 'inflation.'"),
    Series("CPILFESL", "Core CPI", "Inflation", "Index 1982-84=100", "pct", "Monthly",
           "CPI excluding food and energy. The Fed watches this for underlying trend."),
    Series("PCEPI", "Headline PCE", "Inflation", "Index 2017=100", "pct", "Monthly",
           "Personal Consumption Expenditures price index, all items."),
    Series("PCEPILFE", "Core PCE", "Inflation", "Index 2017=100", "pct", "Monthly",
           "Core PCE — the Fed's official 2% inflation target measure."),
    Series("PPIFIS", "PPI Final Demand", "Inflation", "Index 2009=100", "pct", "Monthly",
           "Producer prices. Upstream pressure that can feed consumer inflation."),

    # ---------------- LABOR ----------------
    Series("PAYEMS", "Nonfarm Payrolls", "Labor", "Thousands of persons", "level", "Monthly",
           "Total jobs added/lost. The headline jobs number released first Friday."),
    Series("UNRATE", "Unemployment Rate", "Labor", "Percent", "level", "Monthly",
           "Share of the labor force without a job and actively looking."),
    Series("CIVPART", "Labor Force Participation", "Labor", "Percent", "level", "Monthly",
           "Share of working-age population in the labor force. Context for UNRATE."),
    Series("JTSJOL", "JOLTS Job Openings", "Labor", "Thousands", "level", "Monthly",
           "Open positions. A demand-side read on labor tightness."),
    Series("ICSA", "Initial Jobless Claims", "Labor", "Number", "level", "Weekly",
           "Weekly new unemployment filings. The highest-frequency labor signal."),

    # ---------------- GROWTH ----------------
    Series("GDPC1", "Real GDP", "Growth", "Billions of chained 2017 $", "pct", "Quarterly",
           "Inflation-adjusted output. The broadest measure of growth."),
    Series("PCEC96", "Real Consumer Spending", "Growth", "Billions of chained 2017 $", "pct", "Monthly",
           "Inflation-adjusted PCE. Consumption is ~70% of GDP."),
    Series("DSPIC96", "Real Disposable Income", "Growth", "Billions of chained 2017 $", "pct", "Monthly",
           "After-tax income adjusted for inflation. Fuel for future spending."),
    Series("INDPRO", "Industrial Production", "Growth", "Index 2017=100", "pct", "Monthly",
           "Output of factories, mines, utilities. A cyclical pulse."),
    Series("PSAVERT", "Personal Savings Rate", "Growth", "Percent", "level", "Monthly",
           "Share of disposable income saved. A read on household financial cushion."),

    # ---------------- RATES & CONDITIONS ----------------
    Series("DGS2", "2-Year Treasury", "Rates & Conditions", "Percent", "level", "Daily",
           "Short-end yield. Tracks expected Fed policy."),
    Series("DGS10", "10-Year Treasury", "Rates & Conditions", "Percent", "level", "Daily",
           "Benchmark long-term yield. Drives mortgages and discount rates."),
    Series("T10Y2Y", "10Y-2Y Spread", "Rates & Conditions", "Percent", "level", "Daily",
           "Yield curve slope. Sustained inversion has preceded recessions."),
    Series("FEDFUNDS", "Fed Funds Rate", "Rates & Conditions", "Percent", "level", "Monthly",
           "The Fed's policy rate."),
    Series("NFCI", "Financial Conditions (NFCI)", "Rates & Conditions", "Index", "level", "Weekly",
           "Chicago Fed index. Positive = tighter than average conditions."),
    Series("BAMLH0A0HYM2", "High-Yield OAS", "Rates & Conditions", "Percent", "level", "Daily",
           "High-yield credit spread. The cleanest market read on credit stress."),
]

THEMES = ["Inflation", "Labor", "Growth", "Rates & Conditions"]


def by_theme(theme: str):
    return [s for s in CATALOG if s.theme == theme]


def get(fred_id: str):
    for s in CATALOG:
        if s.fred_id == fred_id:
            return s
    raise KeyError(fred_id)