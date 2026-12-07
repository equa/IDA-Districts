# Glossary of the translations

Terms of the Districts Modeler in every language (OpenSpec change translations-sv-fi-fr-es). A translation uses
the term of this table; a review that changes a term changes it here and in every entry of that language in the
same commit. Status of each language: `languages.json`.

Sources, in this order: the national versions of EN 13941 (SS-EN, SFS-EN, NF EN, UNE-EN) for statics terms; QGIS's
own translations for GIS terms; established district heating terminology for the rest.

## Style per language

Common to all: sentence case as in the English; buttons and menu entries short; placeholders `{}` and HTML tags
kept exactly; units (m, kW, °C, bar, kg/s) unchanged; numbers left as in the source.

| | Form of address | Buttons, menu entries | Notes |
|---|---|---|---|
| sv | *du* (sparingly; prefer imperative) | imperative: *Spara*, *Öppna* | Microsoft Swedish style guide |
| fi | no pronoun; imperative singular in instructions, passive in messages | imperative: *Tallenna*, *Avaa* | Microsoft Finnish style guide; compounds written together |
| fr | *vous* | infinitive: *Enregistrer*, *Ouvrir* | space before `: ; ! ?`; Microsoft French style guide |
| es | *tú* | infinitive: *Guardar*, *Abrir* | `¿…?` and `¡…!`; Spanish of Spain (*costes*, *ordenador*); Microsoft Spanish style guide |

## Kept in English in every language

Districts Modeler, IDA Districts, IDA ICE, ESBO, Modelica, NMF, QGIS, PostgreSQL, PostGIS, OpenStreetMap, MCP,
Parametric Runs, isoplus and product names (isopex, isoclima, isoflex, isocu), EN 13941, DIN/ISO numbers, file
names and extensions (`.prn`, `.idm`), table and column names, variable names (`Qsup_ep`, `PPUMP`).

## Terms

| EN | DE | SV | FI | FR | ES | Note |
|---|---|---|---|---|---|---|
| district heating | Fernwärme | fjärrvärme | kaukolämpö | chauffage urbain | calefacción urbana | |
| district cooling | Fernkälte | fjärrkyla | kaukojäähdytys | froid urbain | refrigeración urbana | |
| district energy system | Fernwärme-/Fernkältesystem | fjärrenergisystem | kaukoenergiajärjestelmä | réseau d'énergie urbain | sistema de energía urbana | |
| network | Netz | nät | verkko | réseau | red | |
| line (feature of a network) | Leitung | ledning | linja | conduite | tramo | a pipe run between two junctions |
| pipe | Rohr | rör | putki | tube | tubería | |
| pipe bundle | Rohrbündel | rörpaket | putkipaketti | faisceau de tubes | haz de tuberías | the pipes of one line in one trench |
| pipe series | Rohrserie | rörserie | putkisarja | série de tubes | serie de tuberías | insulation series |
| sequence (of a pipe bundle) | Sequenz | sekvens | sekvenssi | séquence | secuencia | |
| junction | Knoten | knutpunkt | liitoskohta | nœud | nudo | |
| customer | Abnehmer | kund | asiakas | client | cliente | consumer of the network |
| substation | Übergabestation | undercentral | alakeskus | sous-station | subestación | |
| energy plant | Energiezentrale | produktionsanläggning | tuotantolaitos | centrale de production | central de generación | |
| connection (of a plant or customer) | Anschluss | anslutning | liitäntä | raccordement | conexión | |
| supply / return | Vorlauf / Rücklauf | framledning / returledning | meno / paluu | aller / retour | impulsión / retorno | |
| supply temperature | Vorlauftemperatur | framledningstemperatur | menolämpötila | température de départ | temperatura de impulsión | |
| return temperature | Rücklauftemperatur | returtemperatur | paluulämpötila | température de retour | temperatura de retorno | |
| mass flow | Massenstrom | massflöde | massavirta | débit massique | caudal másico | |
| pressure loss | Druckverlust | tryckfall | painehäviö | perte de charge | pérdida de carga | |
| differential pressure | Differenzdruck | differenstryck | paine-ero | pression différentielle | presión diferencial | |
| heat loss | Wärmeverlust | värmeförlust | lämpöhäviö | perte thermique | pérdida de calor | |
| design capacity | Auslegungsleistung | dimensionerande effekt | mitoitusteho | puissance de dimensionnement | potencia de diseño | |
| peak load | Spitzenlast | topplast | huippukuorma | charge de pointe | carga punta | |
| heat pump | Wärmepumpe | värmepump | lämpöpumppu | pompe à chaleur | bomba de calor | |
| pump | Pumpe | pump | pumppu | pompe | bomba | |
| pipe laying | Leitungsverlegung | ledningsdragning | putkireititys | tracé des conduites | trazado de tuberías | tool that routes lines along streets |
| network topology | Netztopologie | nättopologi | verkon topologia | topologie du réseau | topología de la red | |
| pipe sizing | Rohrdimensionierung | rördimensionering | putkien mitoitus | dimensionnement des tubes | dimensionamiento de tuberías | |
| hydraulic balancing | hydraulischer Abgleich | injustering | hydraulinen tasapainotus | équilibrage hydraulique | equilibrado hidráulico | |
| protected lines | geschützte Leitungen | skyddade ledningar | suojatut linjat | conduites protégées | tramos protegidos | |
| trench | Graben | ledningsgrav | kaivanto | tranchée | zanja | |
| ground collector | Erdkollektor | markkollektor | maakollektori | capteur géothermique horizontal | colector geotérmico horizontal | |
| pre-insulated (bonded) pipe | Kunststoffmantelrohr | förisolerat rör | esieristetty putki | tube préisolé | tubería preaislada | |
| casing | Mantelrohr | mantelrör | suojakuori | tube de protection | tubo de protección | |
| steel pipe | Stahlrohr | stålrör | teräsputki | tube en acier | tubería de acero | |
| flexible pipe | flexibles Rohr | flexibelt rör | taipuisa putki | tube flexible | tubería flexible | |
| plastic pipe | Kunststoffrohr | plaströr | muoviputki | tube en plastique | tubería de plástico | |
| statics | Statik | hållfasthetsberäkning | lujuuslaskenta | calcul statique | cálculo estático | stress analysis of buried pipes |
| limit state | Grenzzustand | gränstillstånd | rajatila | état limite | estado límite | EN 13941 |
| fatigue | Ermüdung | utmattning | väsyminen | fatigue | fatiga | |
| soil cover | Erdüberdeckung | jordtäckning | maapeite | hauteur de recouvrement | recubrimiento | |
| model (IDA model) | Modell | modell | malli | modèle | modelo | |
| template | Vorlage | mall | pohja | modèle | plantilla | IDA template of a customer or plant |
| build (a model) | erstellen | bygga | rakentaa | construire | construir | |
| simulation | Simulation | simulering | simulointi | simulation | simulación | |
| results | Ergebnisse | resultat | tulokset | résultats | resultados | |
| requested outputs | angeforderte Ausgaben | begärda utdata | pyydetyt tulosteet | sorties demandées | salidas solicitadas | |
| climate file | Klimadatei | klimatfil | ilmastotiedosto | fichier climatique | archivo climático | |
| measurement data | Messdaten | mätdata | mittausdata | données de mesure | datos de medición | |
| boundary source | Randbedingungsquelle | randvillkorskälla | reunaehtolähde | source de conditions aux limites | fuente de condiciones de contorno | |
| plant concept | Anlagenkonzept | anläggningskoncept | laitoskonsepti | concept de centrale | concepto de central | |
| project | Projekt | projekt | projekti | projet | proyecto | |
| version | Version | version | versio | version | versión | |
| child version | Unterversion | underversion | aliversio | version enfant | versión hija | |
| layer | Layer | lager | taso | couche | capa | QGIS term |
| feature | Feature/Objekt | objekt | kohde | entité | objeto espacial | QGIS term |
| attribute table | Attributtabelle | attributtabell | ominaisuustietotaulu | table d'attributs | tabla de atributos | QGIS term |
| map canvas | Kartenansicht | kartfönster | karttaikkuna | canevas de carte | vista del mapa | QGIS term |
| building | Gebäude | byggnad | rakennus | bâtiment | edificio | |
| street | Straße | gata | katu | rue | calle | |
| cost optimization | Kostenoptimierung | kostnadsoptimering | kustannusoptimointi | optimisation des coûts | optimización de costes | |
| economic scenario | Wirtschaftlichkeitsszenario | ekonomiskt scenario | taloudellinen skenaario | scénario économique | escenario económico | |
| net present value (NPV) | Kapitalwert (NPV) | nettonuvärde (NPV) | nettonykyarvo (NPV) | valeur actuelle nette (VAN) | valor actual neto (VAN) | |
| stage (of a network) | Ausbaustufe | utbyggnadsetapp | rakennusvaihe | étape | etapa | |
| sensitivity analysis | Sensitivitätsanalyse | känslighetsanalys | herkkyysanalyysi | analyse de sensibilité | análisis de sensibilidad | |
| representative periods | repräsentative Perioden | representativa perioder | edustavat jaksot | périodes représentatives | periodos representativos | |
| iteration | Iteration | iteration | iteraatio | itération | iteración | |
| penalty | Strafkosten | straffkostnad | sakkokustannus | pénalité | penalización | cost optimization |
| report | Bericht | rapport | raportti | rapport | informe | |
| settings | Einstellungen | inställningar | asetukset | paramètres | configuración | |
| database | Datenbank | databas | tietokanta | base de données | base de datos | |
| AI assistant | KI-Assistent | AI-assistent | tekoälyavustaja | assistant IA | asistente de IA | |
| draft | Entwurf | utkast | luonnos | brouillon | borrador | status of a translation |

## Further terms

Decided while writing the Swedish draft; the other languages fill their column in batch 2.

| EN | SV | FI | FR | ES | Note |
|---|---|---|---|---|---|
| run (noun) / reference run | körning / referenskörning | | | | |
| estimate / forecast | uppskattning / prognos | | | | sensitivity analysis |
| variant / base variant | variant / basvariant | | | | |
| design (of the optimized network) | utformning | | | | |
| findings (statics) | anmärkningar | | | | |
| overrides (point / section) | överstyrningar (punkt- / sektions-) | | | | statics |
| expansion pad | expansionsdyna | | | | |
| carrier pipe | medierör | | | | |
| twin pipe | twinrör | | | | |
| pressure rating | tryckklass | | | | |
| utilisation | utnyttjandegrad | | | | |
| weak point | kritisk punkt | | | | hydraulic balancing |
| unmet load / energy | ej täckt last / energi | | | | |
| required load | erforderlig last | | | | |
| comfort violations | komfortavvikelser | | | | |
| pipe potential / pipe margin | ledningspotential / rörmarginal | | | | |
| connection capacity | anslutningskapacitet | | | | |
| escalation (price) | prisökning | | | | |
| residual value / study period | restvärde / kalkylperiod | | | | |
| marginal plant | marginalanläggning | | | | |
| energy carrier | energibärare | | | | |
| route (pipe laying) | sträckning | | | | |
| start-up period (simulation) | insvängningsperiod | | | | |
| invoke (a feature model) | anropa | | | | |
| map (a field) / mapping expression | mappa / mappningsuttryck | | | | |
| parameter mapping | parametertilldelning | | | | |
| supervisory control | överordnad styrning | | | | |
| sensor | givare | | | | |
| merit order | körordning | | | | |
| parent version | överordnad version | | | | |
| load (a version, results) | läsa in | | | | button *Läs in* |
| KPI | nyckeltal | | | | |
| energy reference area (ERA) | Atemp | | | | Swedish BBR term; reviewer to confirm |
| borehole / grout | borrhål / fyllnadsmaterial | | | | |
| local losses (ζ) | engångsförluster | | | | |
| heat exchanger | värmeväxlare | | | | |
| buffer tank / seasonal storage / pit storage | ackumulatortank / säsongslager / groplager | | | | |
| AI job / AI provider | jobb / AI-leverantör | | | | |

Points for the Swedish review: numbers keep the decimal point and `degC` as in the source; names quoted from other
buttons are translated as those buttons; menu paths of other programs (Claude Desktop, ChatGPT) stay English.
