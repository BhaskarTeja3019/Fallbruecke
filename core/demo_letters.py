"""Invented letters used by the demo seed and the files in samples/. No real people or companies."""
from datetime import date


def de(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def dismissal_letter(letter: date, end: date) -> str:
    return f"""Nordlicht Logistik GmbH
Personalabteilung
Lagerstraße 12, 10115 Berlin

Frau Lena Fischer
Beispielweg 3
10405 Berlin

Berlin, den {de(letter)}

Kündigung Ihres Arbeitsverhältnisses

Sehr geehrte Frau Fischer,

hiermit kündigen wir das mit Ihnen bestehende Arbeitsverhältnis ordentlich und fristgerecht zum {de(end)}.
Grund ist die Umstrukturierung der Abteilung Lagerplanung.

Wir weisen Sie darauf hin, dass Sie verpflichtet sind, sich spätestens drei Tage nach Erhalt dieses
Schreibens bei der Agentur für Arbeit arbeitsuchend zu melden.

Mit freundlichen Grüßen

i. A. Thomas Brandt
Leitung Personal
"""


def rent_increase_letter(letter: date, effective: date) -> str:
    return f"""Hausverwaltung Spreeblick GmbH
Uferweg 8, 10997 Berlin

Herrn Jonas Weber
Wiener Straße 21
10999 Berlin

Berlin, den {de(letter)}

Mieterhöhungsverlangen nach § 558 BGB

Sehr geehrter Herr Weber,

im Auftrag der Eigentümerin bitten wir Sie, einer Erhöhung der Nettokaltmiete für Ihre Wohnung
von bisher € 890,00 auf € 980,00 monatlich ab dem {de(effective)} zuzustimmen.
Zur Begründung verweisen wir auf den Berliner Mietspiegel 2026.

Bitte teilen Sie uns Ihre Zustimmung schriftlich mit.

Mit freundlichen Grüßen
Hausverwaltung Spreeblick GmbH
"""


def family_message(sent: date) -> str:
    return f"""Von: Murat Kaya
An: Aylin Kaya
Datum: {de(sent)}
Betreff: Unterhalt

Hallo Aylin,

ab Oktober kann ich keinen Unterhalt mehr für die Kinder zahlen. Ich habe weniger Arbeit.
Wir können ja später darüber reden.

Murat
"""
