"""Local colour pictures matched by material name, independent of front model."""

FRONT_PREFIX = "/assets/part-workstation/front-colours/"
PICTURES = {
    "Agyag szürke": "AN_AGS", "Antracit": "AN_ANT",
    "Beton fehér": "Doroti_BFL", "Canyon": "AN_CAN", "Csíkos tölgy": "AN_CST",
    "Etna": "AN_ETNA", "Fehér": "AN_FEH", "Fehér tölgy": "Doroti_FET",
    "Fjord zöld": "Doroti_FZL", "Ibiza": "AN_IBZ", "Kasmír": "AN_KAS",
    "Néró": "AN_NERO", "Petra": "AN_PTE", "Rusztikus sötét tölgy": "Doroti_RST",
    "San Remo": "AN_SR", "Sonoma": "AN_SONF", "Szürke tölgy": "Doroti_SZU",
    "Világos Szürke": "AN_VS",
}


def colour_image_catalog():
    catalog = {name: {"images": [FRONT_PREFIX + stem + ".jpg"], "crop": True} for name, stem in PICTURES.items()}
    catalog["Antracit kr./Fehér"] = {"images": [FRONT_PREFIX + "AN_ANT.jpg", FRONT_PREFIX + "AN_FEH.jpg"], "crop": True}
    catalog["Artizán tölgy"] = {"images": ["/assets/cutting-plan/colours/artizan-tolgy.webp"], "crop": False}
    catalog["Bianco"] = {"images": ["/assets/cutting-plan/colours/bianco.webp"], "crop": False}
    catalog["Mouse grey"] = {"images": ["/assets/cutting-plan/colours/mouse-grey.jpg"], "crop": False}
    catalog["Fehér fényes evogloss"] = {"images": ["/assets/cutting-plan/colours/evogloss-white.webp"], "crop": False}
    return catalog
