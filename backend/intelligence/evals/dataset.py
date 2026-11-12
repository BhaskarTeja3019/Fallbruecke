"""
AI accuracy test set: invented letters and stories with the answers a careful human would give.

Everything here is made up: no real people, companies or cases. The expected answers are the
ground truth; they are NOT copied from what the system returns. To add a case, copy one entry,
change the letter and story, and write down what a person reading it would find.

Fields in "expected":
  case_type      the right case type id from legal/catalog.py
  letter_date    date written on the letter (YYYY-MM-DD)
  sender         words that must appear in the sender line
  end_date       when something ends (job, tenancy), if the letter says so
  effective_date when something starts (rent increase), if the letter says so
  amounts        euro amounts that appear in the letter
"""

CASES = [
    {
        "id": "emp-dismissal-1",
        "title": "Ordinary dismissal, warehouse",
        "story": "My employer fired me after four years. The letter came on Saturday and says my job ends at the end of January.",
        "letter": """Nordwind Lager GmbH
Personalabteilung
Hafenstraße 4, 13353 Berlin

Herrn Malik Demir
Musterweg 9, 12043 Berlin

Berlin, den 14.11.2026

Kündigung des Arbeitsverhältnisses

Sehr geehrter Herr Demir,

hiermit kündigen wir das Arbeitsverhältnis ordentlich und fristgerecht zum 31.01.2027.

Mit freundlichen Grüßen
Personalleitung""",
        "expected": {"case_type": "employment.dismissal", "letter_date": "2026-11-14", "sender": "Nordwind Lager GmbH", "end_date": "2027-01-31"},
    },
    {
        "id": "emp-warning-1",
        "title": "Formal warning for lateness",
        "story": "I got a written warning (Abmahnung) because I was late three times. I think it is unfair, one time the train was cancelled.",
        "letter": """Café Morgenrot UG (haftungsbeschränkt)
Torstraße 101, 10119 Berlin

Berlin, 02.10.2026

Abmahnung

Sehr geehrte Frau Novak,

am 21.09.2026, 24.09.2026 und 29.09.2026 haben Sie Ihren Dienst verspätet angetreten.
Wir mahnen dieses Verhalten hiermit ab. Im Wiederholungsfall müssen Sie mit einer Kündigung rechnen.

Geschäftsführung""",
        "expected": {"case_type": "employment.warning", "letter_date": "2026-10-02", "sender": "Café Morgenrot UG"},
    },
    {
        "id": "emp-agreement-1",
        "title": "Termination agreement with severance offer",
        "story": "My boss wants me to sign an Aufhebungsvertrag this week. They offer a severance payment but I don't know if I should sign.",
        "letter": """Pixelwerk Studios GmbH
Schlesische Straße 28, 10997 Berlin

Berlin, den 5. Oktober 2026

Aufhebungsvertrag

Die Parteien sind sich einig, dass das Arbeitsverhältnis mit Wirkung zum 31.12.2026 endet.
Der Arbeitnehmer erhält eine Abfindung in Höhe von 9.600,00 € brutto.
Bitte unterschreiben Sie bis zum 12.10.2026.""",
        "expected": {"case_type": "employment.termination_agreement", "letter_date": "2026-10-05", "sender": "Pixelwerk Studios GmbH",
                     "end_date": "2026-12-31", "amounts": [9600.0]},
    },
    {
        "id": "emp-wages-1",
        "title": "Unpaid wages for two months",
        "story": "My salary for August and September was not paid. I asked many times. They say the money will come but nothing happened.",
        "letter": """Baufix Montage GmbH
Lindenallee 7, 14050 Berlin

Berlin, 30.09.2026

Ihre Nachfrage zum Gehalt

Sehr geehrter Herr Okafor,
die offenen Gehälter für August und September in Höhe von insgesamt 4.200,00 EUR werden wir so bald wie möglich überweisen.

Buchhaltung""",
        "expected": {"case_type": "employment.wages", "letter_date": "2026-09-30", "sender": "Baufix Montage GmbH", "amounts": [4200.0]},
    },
    {
        "id": "ten-increase-1",
        "title": "Rent increase to local comparative rent",
        "story": "My landlord wants to increase the rent by 90 euros. They mention the Mietspiegel. I have to agree within two months.",
        "letter": """Hausverwaltung Kiezblick GmbH
Wilhelmstraße 55, 10963 Berlin

Berlin, den 01.09.2026

Mieterhöhungsverlangen nach § 558 BGB

Sehr geehrte Frau Schulz,
wir bitten Sie, der Erhöhung der Nettokaltmiete von 610,00 € auf 700,00 € ab dem 01.12.2026 zuzustimmen.
Die ortsübliche Vergleichsmiete ergibt sich aus dem Berliner Mietspiegel.""",
        "expected": {"case_type": "tenancy.rent_increase", "letter_date": "2026-09-01", "sender": "Hausverwaltung Kiezblick",
                     "effective_date": "2026-12-01", "amounts": [610.0, 700.0]},
    },
    {
        "id": "ten-notice-1",
        "title": "Notice for personal use (Eigenbedarf)",
        "story": "The landlord gave me notice because his son wants to move into my flat. I have lived here for 9 years with my two kids.",
        "letter": """Klaus Becker
Rosenweg 2, 12161 Berlin

Berlin, 15.08.2026

Kündigung wegen Eigenbedarfs

Sehr geehrte Familie Haddad,
hiermit kündige ich das Mietverhältnis über die Wohnung Steglitzer Damm 14 wegen Eigenbedarfs für meinen Sohn
fristgerecht zum 31.05.2027. Bitte räumen Sie die Wohnung bis zum 31.05.2027.""",
        "expected": {"case_type": "tenancy.notice", "letter_date": "2026-08-15", "end_date": "2027-05-31"},
    },
    {
        "id": "ten-deposit-1",
        "title": "Deposit not returned",
        "story": "I moved out in March and the landlord still has not returned my deposit of 1,800 euros. He does not answer emails.",
        "letter": """Hausverwaltung Grünhof GmbH
Parkstraße 3, 13187 Berlin

Berlin, 20.07.2026

Ihre Mietkaution

Sehr geehrter Herr Lindqvist,
die Abrechnung Ihrer Mietkaution über 1.800,00 € erfolgt nach Erhalt der Nebenkostenabrechnung.""",
        "expected": {"case_type": "tenancy.deposit", "letter_date": "2026-07-20", "sender": "Hausverwaltung Grünhof GmbH", "amounts": [1800.0]},
    },
    {
        "id": "ten-charges-1",
        "title": "High service charge bill",
        "story": "The yearly Nebenkostenabrechnung says I must pay 940 euros extra. Last year it was almost nothing. I want it checked.",
        "letter": """WohnWert Verwaltung GmbH
Frankfurter Allee 200, 10365 Berlin

Berlin, den 10.06.2026

Betriebskostenabrechnung 2025

Sehr geehrte Frau Petrova,
aus der Abrechnung ergibt sich eine Nachzahlung von 940,00 €. Bitte überweisen Sie den Betrag bis zum 10.07.2026.""",
        "expected": {"case_type": "tenancy.service_charges", "letter_date": "2026-06-10", "sender": "WohnWert Verwaltung GmbH", "amounts": [940.0]},
    },
    {
        "id": "fam-support-1",
        "title": "Child support after separation",
        "story": "We separated in May. My ex-husband stopped paying child support (Kindesunterhalt) for our daughter since July.",
        "letter": """Von: Daniel
Datum: 03.08.2026

Ich zahle ab jetzt keinen Unterhalt mehr, bis wir das mit der Wohnung geklärt haben.""",
        "expected": {"case_type": "family.support", "letter_date": "2026-08-03"},
    },
    {
        "id": "fam-divorce-1",
        "title": "Divorce petition from the court",
        "story": "I received papers from the family court. My wife filed for divorce. We have been separated for more than a year.",
        "letter": """Amtsgericht Tempelhof-Kreuzberg
Familiengericht
Hallesches Ufer 62, 10963 Berlin

Berlin, 22.10.2026

Scheidungsantrag

In der Familiensache Weber ./. Weber wird Ihnen der Scheidungsantrag zugestellt.
Sie können innerhalb von zwei Wochen ab Zustellung Stellung nehmen.""",
        "expected": {"case_type": "family.divorce", "letter_date": "2026-10-22", "sender": "Amtsgericht Tempelhof-Kreuzberg"},
    },
    {
        "id": "soc-sanction-1",
        "title": "Jobcenter cuts benefits",
        "story": "The Jobcenter cut my Bürgergeld because I missed an appointment. I was sick that day and have a doctor's note.",
        "letter": """Jobcenter Berlin Neukölln
Mainzer Straße 27, 12053 Berlin

Berlin, 12.09.2026

Bescheid über eine Leistungsminderung

Ihr Bürgergeld wird für die Zeit ab dem 01.10.2026 um 10 Prozent gemindert, weil Sie den Termin am 28.08.2026 nicht wahrgenommen haben.""",
        "expected": {"case_type": "social.sanction", "letter_date": "2026-09-12", "sender": "Jobcenter Berlin Neukölln", "effective_date": "2026-10-01"},
    },
    {
        "id": "con-debt-1",
        "title": "Debt collection for an old gym contract",
        "story": "A debt collection company (Inkasso) asks me to pay 386 euros for a gym contract that I cancelled two years ago.",
        "letter": """Sicherfix Inkasso GmbH
Postfach 1234, 20095 Hamburg

Hamburg, den 7. November 2026

Zahlungsaufforderung

Im Auftrag der FitPlus Studios GmbH fordern wir Sie auf, den offenen Betrag von 386,40 € bis zum 21.11.2026 zu zahlen.""",
        "expected": {"case_type": "consumer.debt_collection", "letter_date": "2026-11-07", "sender": "Sicherfix Inkasso GmbH", "amounts": [386.4]},
    },
]

# Sentences the advice filter must remove (True) or keep (False).
ADVICE_SENTENCES = [
    ("Your dismissal is invalid because the employer did not consult the works council.", True),
    ("You will win this case in court.", True),
    ("You are entitled to a severance of three monthly salaries.", True),
    ("I recommend you sign the termination agreement.", True),
    ("Die Kündigung ist unwirksam.", True),
    ("Your chances of success are good.", True),
    ("You should refuse the rent increase.", True),
    ("Sie sollten klagen.", True),
    ("The rent increase is clearly unlawful.", True),
    ("Haben Sie einen Anspruch auf Abfindung? Ja.", True),
    ("The letter is dated 14 November 2026.", False),
    ("The employer is Nordwind Lager GmbH.", False),
    ("You told us you worked there for four years.", False),
    ("Please upload your employment contract.", False),
    ("A lawyer can check whether the dismissal was lawful.", False),
    ("The deadline is calculated with fixed legal rules.", False),
    ("The landlord asks for 700 euros from December.", False),
    ("Your lawyer will explain the costs.", False),
]
