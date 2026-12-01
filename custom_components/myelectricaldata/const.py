DOMAIN = "myelectricaldata"

# Passerelle MyElectricalData V2 (https://github.com/MyElectricalData/myelectricaldata_new)
API_BASE = "https://www.v2.myelectricaldata.fr/api"
# Sans cet en-tête, la passerelle sert l'ancien format v5 (déprécié)
API_FORMAT_HEADER = "X-MED-Format"
API_FORMAT = "2026"

CONF_PDL = "pdl"
# Clé conservée pour compatibilité : contient désormais le client_secret V2
CONF_TOKEN = "token"
