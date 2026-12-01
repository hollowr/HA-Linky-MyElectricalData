# MyElectricalData — Linky pour Home Assistant

Intégration personnalisée pour Home Assistant permettant de suivre la consommation électrique d'un compteur Linky via la passerelle [MyElectricalData V2](https://www.v2.myelectricaldata.fr) ([code source](https://github.com/MyElectricalData/myelectricaldata_new)).

## Fonctionnalités

- Puissance (W) — dernier point de la courbe de charge 30 min (J-1)
- Consommation du jour en cours (kWh)
- Consommation de la veille (kWh)
- Consommation sur les 7 derniers jours (kWh)
- Puissance de pointe du jour (W)
- **Injection automatique de l'historique complet** dans le dashboard Énergie de HA (depuis janvier 2025)

## Prérequis

- Un compteur Linky
- Un compte sur [www.v2.myelectricaldata.fr](https://www.v2.myelectricaldata.fr) avec le consentement Enedis accordé
- Le `client_secret` de ce compte (page **Mon compte**)
- Votre numéro PDL (14 chiffres) — facultatif si un seul PDL est rattaché au compte

## Installation

### Via HACS (recommandé)

1. Dans HACS → Intégrations → ⋮ → Dépôts personnalisés
2. Ajouter `https://github.com/hollowr/HA-Linky-MyElectricalData` en catégorie **Intégration**
3. Télécharger l'intégration
4. Redémarrer Home Assistant

### Installation manuelle

Copier le dossier `custom_components/myelectricaldata` dans le répertoire `config/custom_components/` de votre installation Home Assistant, puis redémarrer.

## Configuration

1. Aller dans **Paramètres → Appareils et services → Ajouter une intégration**
2. Rechercher **MyElectricalData**
3. Saisir votre `client_secret` V2 et, si besoin, votre numéro PDL

## Migration depuis la V1 (ancienne passerelle)

La passerelle `www.myelectricaldata.fr` (V1) est remplacée par `www.v2.myelectricaldata.fr`. Les comptes et tokens V1 **ne sont pas repris** :

1. Si ce n'est pas déjà fait, créer un compte sur [www.v2.myelectricaldata.fr](https://www.v2.myelectricaldata.fr) et redonner le consentement Enedis (le PDL doit apparaître dans le tableau de bord V2)
2. Mettre à jour l'intégration (HACS) puis redémarrer Home Assistant
3. HA signale « Réauthentification requise » : saisir le `client_secret` V2

Les entités, le PDL et l'historique local (`.storage/myelectricaldata_history_<PDL>.json`) sont conservés.

## API utilisée

| Usage | Endpoint V2 |
|-------|-------------|
| Validation / détection des PDL | `GET /api/pdl` |
| Consommation journalière (Wh) | `GET /api/enedis/consumption/daily/{pdl}?start=&end=` |
| Courbe de charge 30 min (W) | `GET /api/enedis/consumption/detail/{pdl}?start=&end=` |

- Authentification : `Authorization: Bearer <client_secret>`
- En-tête `X-MED-Format: 2026` : réponses au format Data Connect 2026 (`data.grandeur[0].points[] = {v, d}`) ; sans lui, la passerelle sert l'ancien format v5, déprécié
- `end` est exclu (données jusqu'à J-1)
- Quota dépassé (`RATE_LIMIT_EXCEEDED` / HTTP 429) : les dernières valeurs connues sont conservées

## Capteurs créés

| Entité | Description | Unité |
|--------|-------------|-------|
| `sensor.linky_energie_totale` | Énergie totale cumulée *(à utiliser dans le dashboard Énergie)* | kWh |
| `sensor.linky_puissance_actuelle` | Puissance instantanée | W |
| `sensor.linky_consommation_aujourd_hui` | Consommation du jour | kWh |
| `sensor.linky_consommation_hier` | Consommation de la veille | kWh |
| `sensor.linky_consommation_semaine` | Consommation sur 7 jours | kWh |
| `sensor.linky_puissance_max_aujourd_hui` | Puissance de pointe du jour | W |

## Dashboard Énergie

Pour afficher les données dans le dashboard Énergie de Home Assistant :

1. **Paramètres → Énergie → Réseau électrique → Ajouter consommation**
2. Sélectionner `sensor.linky_energie_totale`

L'historique complet (depuis janvier 2025) est récupéré par tranches de 365 jours si le cache local est vide, puis injecté automatiquement au premier démarrage — les données apparaissent immédiatement dans le dashboard.

## Remarques

- Les données Linky ont un délai d'environ 24h — la consommation d'aujourd'hui sera visible demain
- Les données sont rafraîchies toutes les 6 heures ; le journalier n'est interrogé qu'une fois par jour
- L'historique journalier est mis en cache localement dans `.storage/myelectricaldata_history_<PDL>.json`

## Licence

MIT
