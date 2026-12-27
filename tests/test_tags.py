import json

import pytest

from homenotif import tags
from homenotif.models import Listing

Y, N, U = True, False, None  # has it, doesn't have it, not mentioned or unclear

SENTENCES = [
    ("parking", "Pas de place de parc", N),
    ("parking", "L'immeuble ne dispose pas de place de parc.", N),
    ("parking", "Aucune place de stationnement disponible", N),
    ("parking", "Il n'y a malheureusement pas de places de parking disponibles pour les 2.5 pièces.", N),
    ("parking", "Place de parc non disponible", N),
    ("parking", "Place de parc : non", N),
    ("parking", "Place de parc extérieure Fr. 50.- (non compris dans le loyer)", Y),
    ("parking", "Une place de parc, qui n'est pas comprise dans le loyer, est à louer", Y),
    ("parking", "Pas de place de parc intérieure. Place de parc extérieure à CHF 50.-", Y),
    ("parking", "Parking public à proximité", U),
    ("parking", "Possibilité de louer une place de parc", Y),
    ("parking", "Sans balcon mais avec place de parc", Y),
    ("balcony", "Sans balcon mais avec place de parc", N),
    ("parking", "Cuisine sans lave-vaisselle, cave, place de parc", Y),
    ("balcony", "Séjour lumineux, pas de balcon, sans terrasse", N),
    ("lift", "Sans balcon ni ascenseur", N),
    ("balcony", "Sans balcon ni ascenseur", N),
    ("balcony", "Ce logement ne dispose pas de balcon", N),
    ("balcony", "Appartement sans vis-à-vis avec grand balcon", Y),
    ("balcony", "Balcon non couvert", Y),
    ("lift", "4e étage (sans ascenseur)", N),
    ("lift", "L'immeuble ne possède ni ascenseur ni cave", N),
    ("lift", "Immeuble avec ascenseur", Y),
    ("pets", "Animaux non admis", N),
    ("pets", "Les animaux ne sont pas acceptés", N),
    ("pets", "Animaux interdits", N),
    ("pets", "Les chiens et chats sont interdits dans l'immeuble", N),
    ("pets", "Non-fumeur ; petits animaux de compagnie autorisés", Y),
    ("pets", "Animaux acceptés", Y),
    ("pets", "Pas d'animaux", N),
    ("pets", "Animaux domestiques sur demande", U),
    ("pets", "Quartier calme, parc à chiens à 2 min", U),
    ("pets", "Chiens interdits, chats acceptés", U),
    ("garage", "Pas de garage, mais une place de parc extérieure", N),
    ("parking", "Pas de garage, mais une place de parc extérieure", Y),
    ("garage", "Garage en sus, pas inclus", Y),
    ("parking", "Kein Parkplatz vorhanden", N),
    ("parking", "Parkplätze sind leider nicht vorhanden", N),
    ("parking", "Es stehen keine Parkplätze zur Verfügung", N),
    ("parking", "Aussenparkplatz Fr. 50.- (nicht im Mietzins inbegriffen)", Y),
    ("parking", "Ein Aussenparkplatz kann dazugemietet werden", Y),
    ("parking", "Ohne Parkplatz", N),
    ("balcony", "Wohnung ohne Balkon", N),
    ("balcony", "Kein Balkon, aber grosser Garten", N),
    ("balcony", "Balkon und Terrasse", Y),
    ("balcony", "Die Wohnung verfügt über keinen Balkon", N),
    ("balcony", "Die Wohnung hat weder Balkon noch Lift", N),
    ("lift", "Die Wohnung hat weder Balkon noch Lift", N),
    ("lift", "3. Stock ohne Lift", N),
    ("lift", "Lift vorhanden", Y),
    ("pets", "Keine Haustiere", N),
    ("pets", "Haustiere sind nicht erlaubt", N),
    ("pets", "Haustiere nicht gestattet", N),
    ("pets", "Haustiere erlaubt", Y),
    ("pets", "Haustiere willkommen", Y),
    ("pets", "Nichtraucher, Haustiere erlaubt", Y),
    ("garage", "Tiefgarage vorhanden, nicht im Preis enthalten", Y),
    ("garage", "Keine Garage", N),
    ("balcony", "Appartamento senza balcone", N),
    ("balcony", "Ampio balcone", Y),
    ("lift", "Senza ascensore", N),
    ("parking", "Nessun posto auto", N),
    ("parking", "Posto auto non incluso nell'affitto", Y),
    ("pets", "Animali non ammessi", N),
    ("pets", "Animali ammessi", Y),
    ("parking", "Non ci sono parcheggi", N),
    ("parking", "No parking available", N),
    ("parking", "There is no parking space", N),
    ("parking", "Parking space not included in the rent", Y),
    ("balcony", "Flat without balcony", N),
    ("pets", "Pets are not allowed", N),
    ("pets", "No pets", N),
    ("pets", "Pets allowed", Y),
    ("lift", "There is no elevator", N),
    ("lift", "No smoking. Elevator in the building", Y),
    ("parking", "Il n'est pas possible de louer de places de parc", N),
    ("parking", "Aucun parking n'est prévu pour ce logement", N),
    ("parking", "L'appartement est loué sans place de stationnement", N),
    ("parking", "Stationnement : aucun", N),
    ("parking", "Pas de frais cachés, place de parc offerte", Y),
    ("parking", "Toutes les places de parc sont déjà louées", N),
    ("balcony", "Malheureusement, l'appartement n'a pas de balcon.", N),
    ("balcony", "Balcon : non", N),
    ("balcony", "Aucun vis-à-vis depuis le balcon", Y),
    ("balcony", "Il n'y a ni terrasse ni balcon", N),
    ("lift", "Attention : 5ème étage, pas d'ascenseur !", N),
    ("lift", "Immeuble dépourvu d'ascenseur", N),
    ("lift", "Accès sans marches grâce à l'ascenseur", Y),
    ("pets", "Nous n'acceptons pas les animaux", N),
    ("pets", "Les chats sont tolérés", Y),
    ("pets", "Animaux de compagnie : pas autorisés", N),
    ("pets", "Haustierhaltung ist nicht gestattet", N),
    ("pets", "Haustiere auf Anfrage", U),
    ("balcony", "Leider hat die Wohnung keinen Balkon", N),
    ("lift", "Lift ist keiner vorhanden", N),
    ("garage", "Garagenplatz kann nicht gemietet werden", N),
    ("parking", "Parkplatz nicht inklusive, CHF 80.-", Y),
    ("balcony", "L'appartamento non dispone di balcone", N),
    ("pets", "We do not accept pets", N),
    ("garden", "Appartement avec jardin privatif", Y), ("garden", "Pas de jardin", N),
    ("garden", "Balcon, à deux pas du jardin d'enfants", U), ("garden", "Kein Balkon, aber grosser Garten", Y),
    ("garden", "Grand balcon donnant sur le jardin", U), ("garden", "Balkon mit Blick auf den Garten", U),
    ("garden", "Appartement en rez-de-jardin", U), ("garden", "Situé à la rue des Jardins 5", U),
    ("lift", "Ascenseur, à deux pas de la gare", Y), ("lift", "Immeuble avec ascenseur et sans vis-à-vis", Y),
    ("parking", "Le loyer ne comprend pas la place de parc", U),
]


@pytest.mark.parametrize("tag, sentence, expected", SENTENCES)
def test_sentences(tag, sentence, expected):
    assert tags.from_text(tag, sentence)[0] is expected


@pytest.mark.parametrize("title, text, floor", [
    ("Appartement 4.5 pièces au 4ème étage", "", 4),
    ("3.5 Zimmerwohnung im 1. OG", "", 1),
    ("Wohnung", "Die Wohnung liegt im 2. Stock.", 2),
    ("Studio", "Situé au rez-de-chaussée surélevé.", 0),
    ("2.5 pièces du 1er au 13ème étage", "", None),
    ("Appartement", "Au 3ème étage. Buanderie au rez.", None),
    ("Appartement au 3ème étage", "Buanderie au rez.", 3),
    ("Appartement", "Immeuble de 5 étages", None),
])
def test_floor(title, text, floor):
    assert tags.floor_from_text(title, text)[0] == floor


def listing(**kw):
    return Listing(**({"source": "flatfox", "source_id": "1", "url": "u", "title": "Nice flat"} | kw))


def test_stated_features_and_text_together():
    found = tags.tag(listing(floor=0, features=["lift", "balcony_or_garden", "pets"], description="Place de parc CHF 50.-"))
    assert {name: t["value"] for name, t in found.items()} == {
        "floor": 0, "balcony": True, "parking": True, "lift": True, "pets": True}
    assert found["lift"]["why"] == "Flatfox feature list" and found["parking"]["why"] == "Place de parc CHF 50.-"


def test_text_that_says_no_beats_the_feature_list():
    found = tags.tag(listing(features=["balcony_or_garden"], description="Pas de balcon, sans terrasse"))
    assert found["balcony"]["value"] is False


def test_no_parking_for_this_flat_beats_the_garage_of_the_building():
    found = tags.tag(listing(features=["garage"], description="Il n'y a pas de places de parking pour ce logement."))
    assert found["parking"]["value"] is False and "garage" not in found


def test_balcony_or_garden():
    found = tags.tag(listing(features=["balcony_or_garden"], description="Grand jardin privatif"))
    assert set(found) == {"garden"}
    json.dumps(found)
