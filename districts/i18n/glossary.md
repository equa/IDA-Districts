# Glossary of the translations

Terms of the Districts Modeler in every language (OpenSpec change translations-sv-fi-fr-es). A translation uses
the term of this table; a review that changes a term changes it here and in every entry of that language in the
same commit. Status of each language: `languages.json`.

Sources, in this order: the national versions of EN 13941 (SS-EN, SFS-EN, NF EN, UNE-EN, ДСТУ EN) for statics terms; QGIS's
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
| uk | *ви* (lower case, sparingly; prefer impersonal) | infinitive: *Зберегти*, *Відкрити* | orthography of 2019 (*проєкт*); apostrophe ’ (U+2019); quotation marks as in the source; a text with a number is phrased for any plural form (*Видалено труб: {}*); Microsoft Ukrainian style guide |

## Kept in English in every language

Districts Modeler, IDA Districts, IDA ICE, ESBO, Modelica, NMF, QGIS, PostgreSQL, PostGIS, OpenStreetMap, MCP,
Parametric Runs, isoplus and product names (isopex, isoclima, isoflex, isocu), EN 13941, DIN/ISO numbers, file
names and extensions (`.prn`, `.idm`), table and column names, variable names (`Qsup_ep`, `PPUMP`).

## Terms

| EN | DE | SV | FI | FR | ES | UK | Note |
|---|---|---|---|---|---|---|---|
| district heating | Fernwärme | fjärrvärme | kaukolämpö | chauffage urbain | calefacción urbana | централізоване теплопостачання | |
| district cooling | Fernkälte | fjärrkyla | kaukojäähdytys | froid urbain | refrigeración urbana | централізоване холодопостачання | |
| district energy system | Fernwärme-/Fernkältesystem | fjärrenergisystem | kaukoenergiajärjestelmä | réseau d'énergie urbain | sistema de energía urbana | система централізованого енергопостачання | |
| network | Netz | nät | verkko | réseau | red | мережа | |
| line (feature of a network) | Leitung | ledning | linja | conduite | tramo | трубопровід | a pipe run between two junctions |
| pipe | Rohr | rör | putki | tube | tubería | труба | |
| pipe bundle | Rohrbündel | rörpaket | putkipaketti | faisceau de tubes | haz de tuberías | пакет труб | the pipes of one line in one trench |
| pipe series | Rohrserie | rörserie | putkisarja | série de tubes | serie de tuberías | серія труб | insulation series |
| sequence (of a pipe bundle) | Sequenz | sekvens | sekvenssi | séquence | secuencia | послідовність | |
| junction | Knoten | knutpunkt | liitoskohta | nœud | nudo | вузол | |
| customer | Abnehmer | kund | asiakas | client | cliente | споживач | consumer of the network |
| substation | Übergabestation | undercentral | alakeskus | sous-station | subestación | тепловий пункт | |
| energy plant | Energiezentrale | produktionsanläggning | tuotantolaitos | centrale de production | central de generación | енергоджерело | |
| connection (of a plant or customer) | Anschluss | anslutning | liitäntä | raccordement | conexión | приєднання | |
| supply / return | Vorlauf / Rücklauf | framledning / returledning | meno / paluu | aller / retour | impulsión / retorno | подавальний / зворотний | |
| supply temperature | Vorlauftemperatur | framledningstemperatur | menolämpötila | température de départ | temperatura de impulsión | температура подачі | |
| return temperature | Rücklauftemperatur | returtemperatur | paluulämpötila | température de retour | temperatura de retorno | температура зворотного теплоносія | |
| mass flow | Massenstrom | massflöde | massavirta | débit massique | caudal másico | масова витрата | |
| pressure loss | Druckverlust | tryckfall | painehäviö | perte de charge | pérdida de carga | втрата тиску | |
| differential pressure | Differenzdruck | differenstryck | paine-ero | pression différentielle | presión diferencial | перепад тиску | |
| heat loss | Wärmeverlust | värmeförlust | lämpöhäviö | perte thermique | pérdida de calor | теплові втрати | |
| design capacity | Auslegungsleistung | dimensionerande effekt | mitoitusteho | puissance de dimensionnement | potencia de diseño | розрахункова потужність | |
| peak load | Spitzenlast | topplast | huippukuorma | charge de pointe | carga punta | пікове навантаження | |
| heat pump | Wärmepumpe | värmepump | lämpöpumppu | pompe à chaleur | bomba de calor | тепловий насос | |
| pump | Pumpe | pump | pumppu | pompe | bomba | насос | |
| pipe laying | Leitungsverlegung | ledningsdragning | putkireititys | tracé des conduites | trazado de tuberías | трасування трубопроводів | tool that routes lines along streets |
| network topology | Netztopologie | nättopologi | verkon topologia | topologie du réseau | topología de la red | топологія мережі | |
| pipe sizing | Rohrdimensionierung | rördimensionering | putkien mitoitus | dimensionnement des tubes | dimensionamiento de tuberías | підбір діаметрів труб | |
| hydraulic balancing | hydraulischer Abgleich | injustering | hydraulinen tasapainotus | équilibrage hydraulique | equilibrado hidráulico | гідравлічне балансування | |
| protected lines | geschützte Leitungen | skyddade ledningar | suojatut linjat | conduites protégées | tramos protegidos | захищені трубопроводи | |
| trench | Graben | ledningsgrav | kaivanto | tranchée | zanja | траншея | |
| ground collector | Erdkollektor | markkollektor | maakollektori | capteur géothermique horizontal | colector geotérmico horizontal | ґрунтовий колектор | |
| pre-insulated (bonded) pipe | Kunststoffmantelrohr | förisolerat rör | esieristetty putki | tube préisolé | tubería preaislada | попередньо ізольована труба | |
| casing | Mantelrohr | mantelrör | suojakuori | tube de protection | tubo de protección | труба-оболонка | |
| steel pipe | Stahlrohr | stålrör | teräsputki | tube en acier | tubería de acero | сталева труба | |
| flexible pipe | flexibles Rohr | flexibelt rör | taipuisa putki | tube flexible | tubería flexible | гнучка труба | |
| plastic pipe | Kunststoffrohr | plaströr | muoviputki | tube en plastique | tubería de plástico | полімерна труба | |
| statics | Statik | hållfasthetsberäkning | lujuuslaskenta | calcul statique | cálculo estático | розрахунок на міцність | stress analysis of buried pipes |
| limit state | Grenzzustand | gränstillstånd | rajatila | état limite | estado límite | граничний стан | EN 13941 |
| fatigue | Ermüdung | utmattning | väsyminen | fatigue | fatiga | втома | |
| soil cover | Erdüberdeckung | jordtäckning | maapeite | hauteur de recouvrement | recubrimiento | висота засипки | |
| model (IDA model) | Modell | modell | malli | modèle | modelo | модель | |
| template | Vorlage | mall | pohja | modèle | plantilla | шаблон | IDA template of a customer or plant |
| build (a model) | erstellen | bygga | rakentaa | construire | construir | побудувати | |
| simulation | Simulation | simulering | simulointi | simulation | simulación | симуляція | |
| results | Ergebnisse | resultat | tulokset | résultats | resultados | результати | |
| requested outputs | angeforderte Ausgaben | begärda utdata | pyydetyt tulosteet | sorties demandées | salidas solicitadas | запитані вихідні величини | |
| climate file | Klimadatei | klimatfil | ilmastotiedosto | fichier climatique | archivo climático | кліматичний файл | |
| measurement data | Messdaten | mätdata | mittausdata | données de mesure | datos de medición | дані вимірювань | |
| boundary source | Randbedingungsquelle | randvillkorskälla | reunaehtolähde | source de conditions aux limites | fuente de condiciones de contorno | джерело граничних умов | |
| plant concept | Anlagenkonzept | anläggningskoncept | laitoskonsepti | concept de centrale | concepto de central | концепція енергоджерела | |
| project | Projekt | projekt | projekti | projet | proyecto | проєкт | |
| version | Version | version | versio | version | versión | версія | |
| child version | Unterversion | underversion | aliversio | version enfant | versión hija | дочірня версія | |
| layer | Layer | lager | taso | couche | capa | шар | QGIS term |
| feature | Feature/Objekt | objekt | kohde | entité | objeto espacial | об’єкт | QGIS term |
| attribute table | Attributtabelle | attributtabell | ominaisuustietotaulu | table d'attributs | tabla de atributos | таблиця атрибутів | QGIS term |
| map canvas | Kartenansicht | kartfönster | karttaikkuna | canevas de carte | vista del mapa | полотно карти | QGIS term |
| building | Gebäude | byggnad | rakennus | bâtiment | edificio | будівля | |
| street | Straße | gata | katu | rue | calle | вулиця | |
| cost optimization | Kostenoptimierung | kostnadsoptimering | kustannusoptimointi | optimisation des coûts | optimización de costes | оптимізація витрат | |
| economic scenario | Wirtschaftlichkeitsszenario | ekonomiskt scenario | taloudellinen skenaario | scénario économique | escenario económico | економічний сценарій | |
| net present value (NPV) | Kapitalwert (NPV) | nettonuvärde (NPV) | nettonykyarvo (NPV) | valeur actuelle nette (VAN) | valor actual neto (VAN) | чиста приведена вартість (NPV) | |
| stage (of a network) | Ausbaustufe | utbyggnadsetapp | rakennusvaihe | étape | etapa | етап розбудови | |
| sensitivity analysis | Sensitivitätsanalyse | känslighetsanalys | herkkyysanalyysi | analyse de sensibilité | análisis de sensibilidad | аналіз чутливості | |
| representative periods | repräsentative Perioden | representativa perioder | edustavat jaksot | périodes représentatives | periodos representativos | репрезентативні періоди | |
| iteration | Iteration | iteration | iteraatio | itération | iteración | ітерація | |
| penalty | Strafkosten | straffkostnad | sakkokustannus | pénalité | penalización | штраф | cost optimization |
| report | Bericht | rapport | raportti | rapport | informe | звіт | |
| settings | Einstellungen | inställningar | asetukset | paramètres | configuración | налаштування | |
| database | Datenbank | databas | tietokanta | base de données | base de datos | база даних | |
| AI assistant | KI-Assistent | AI-assistent | tekoälyavustaja | assistant IA | asistente de IA | ШІ-асистент | |
| draft | Entwurf | utkast | luonnos | brouillon | borrador | чернетка | status of a translation |

## Further terms

Decided while writing the Swedish draft; the other languages fill their column in batch 2.

| EN | SV | FI | FR | ES | UK | Note |
|---|---|---|---|---|---|---|
| run (noun) / reference run | körning / referenskörning | | | | запуск / еталонний запуск | |
| estimate / forecast | uppskattning / prognos | | | | оцінка / прогноз | sensitivity analysis |
| variant / base variant | variant / basvariant | | | | варіант / базовий варіант | |
| design (of the optimized network) | utformning | | | | конфігурація | |
| findings (statics) | anmärkningar | | | | зауваження | |
| overrides (point / section) | överstyrningar (punkt- / sektions-) | | | | перевизначення (точок / ділянок) | statics |
| expansion pad | expansionsdyna | | | | компенсаційна подушка | |
| carrier pipe | medierör | | | | робоча труба | |
| twin pipe | twinrör | | | | здвоєна труба | |
| pressure rating | tryckklass | | | | клас тиску | |
| utilisation | utnyttjandegrad | | | | коефіцієнт використання | |
| weak point | kritisk punkt | | | | критична точка | hydraulic balancing |
| unmet load / energy | ej täckt last / energi | | | | непокрите навантаження / непокрита енергія | |
| required load | erforderlig last | | | | необхідне навантаження | |
| comfort violations | komfortavvikelser | | | | порушення комфорту | |
| pipe potential / pipe margin | ledningspotential / rörmarginal | | | | потенціал трубопроводів / запас труби | |
| connection capacity | anslutningskapacitet | | | | потужність приєднання | |
| escalation (price) | prisökning | | | | зростання цін | |
| residual value / study period | restvärde / kalkylperiod | | | | залишкова вартість / розрахунковий період | |
| marginal plant | marginalanläggning | | | | замикальне енергоджерело | |
| energy carrier | energibärare | | | | енергоносій | |
| route (pipe laying) | sträckning | | | | траса | |
| start-up period (simulation) | insvängningsperiod | | | | період розгону | |
| invoke (a feature model) | anropa | | | | викликати | |
| map (a field) / mapping expression | mappa / mappningsuttryck | | | | зіставити / вираз зіставлення | |
| parameter mapping | parametertilldelning | | | | зіставлення параметрів | |
| supervisory control | överordnad styrning | | | | керування верхнього рівня | |
| sensor | givare | | | | датчик | |
| merit order | körordning | | | | порядок завантаження | |
| parent version | överordnad version | | | | батьківська версія | |
| load (a version, results) | läsa in | | | | завантажити | button *Läs in* |
| KPI | nyckeltal | | | | ключовий показник | |
| energy reference area (ERA) | Atemp | | | | опалювана площа | Swedish BBR term; reviewer to confirm |
| borehole / grout | borrhål / fyllnadsmaterial | | | | свердловина / тампонажний розчин | |
| local losses (ζ) | engångsförluster | | | | місцеві втрати | |
| heat exchanger | värmeväxlare | | | | теплообмінник | |
| buffer tank / seasonal storage / pit storage | ackumulatortank / säsongslager / groplager | | | | бак-акумулятор / сезонний акумулятор / котлованний акумулятор | |
| AI job / AI provider | jobb / AI-leverantör | | | | завдання / постачальник ШІ | |

Ukrainian was added on its own (2026-12), before batch 2. Points for the Ukrainian review: *трубопровід* for a line and *труба* for a pipe; *енергоджерело* for an energy plant; *симуляція* for a simulation (keeps *модель* for the IDA model); *розрахунок на міцність* for statics; *температура зворотного теплоносія*; decimal point, `degC` and Latin units as in the source; the QGIS menu *Plugins* is written *Плагіни* (to be checked against the Ukrainian QGIS); *стикування* for the transition between a flexible and a rigid pipe (*перехід* is the reducer); *покриття* for the surface of a trench; *файл-джерело* for a source file.

Points for the Swedish review: numbers keep the decimal point and `degC` as in the source; names quoted from other
buttons are translated as those buttons; menu paths of other programs (Claude Desktop, ChatGPT) stay English.
