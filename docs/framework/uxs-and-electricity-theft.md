# Owner framework: unmanned systems and electricity theft

> UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY
>
> **Owner judgment, not sourced fact (CLAUDE.md rule 2).** This framework condenses the owner's working notes ("UxS Power", 2026-11-13). It shapes prompts, PIRs, categories and scoring. Nothing here is stored or shown as a finding. Records come only from cited sources.

The system collects, normalizes, classifies, deduplicates, enriches and alerts. It does not make final attribution decisions.

## 1. Unmanned systems (UxS)

### Working assessment
- **Platforms:**
  - TCO capability is mainly commercial and modular: commercial small drones (sUAS, such as DJI Mavic and Matrice or Autel EVO) and improvised FPV drones.
  - Ground (UGV) and maritime (USV) systems are less mature, but cost and technical barriers are falling.
- **Acquisition:** most systems are bought through licit or gray-market channels and adapted locally. Direct foreign state assistance is less likely than indirect knowledge transfer and commercial training.
- **Missions:**
  - surveillance and force protection dominate day-to-day use;
  - the low-cost aerial explosive carrier is the highest-threat use;
  - the value of cheap FPV drones is growing because they need little infrastructure.
- **Indicators:** the most reliable indicators combine several things: procurement anomalies, trained operators, battery and charging infrastructure, recurring flight patterns, and links to TCO locations. The aircraft alone is a weak indicator.
- **Escalation ladder** (not every group climbs it, and the simplest rungs already produce effects):
  1. observation drones
  2. thermal reconnaissance
  3. FPV and low-level flight
  4. payload drops
  5. one-way attacks
  6. coordinated multi-drone operations
  7. relays and repeaters
  8. more advanced autonomy

### Categories used in extraction
| Dimension | Values |
|---|---|
| Platform | `suas_multirotor`, `fpv`, `fixed_wing`, `heavy_lift_or_hybrid`, `ugv`, `usv`, `unknown` |
| Mission | `surveillance`, `route_security`, `overwatch`, `attack`, `logistics`, `coercion_or_propaganda`, `surveillance_of_security_forces`*, `monitoring_economic_activity` |
| Payload | `explosive_or_grenade`, `ied`, `camera_or_thermal`, `release_mechanism`, `supply`, `loudspeaker_or_light`, `none_reported` |
| Activity | `employment`, `recovery_or_seizure`, `procurement_or_import`, `assembly_or_modification`, `training`, `prosecution` |
| Capability (rungs 6–8, as reported) | `coordinated_multi_uxs` (two or more unmanned systems used together in one operation), `relay_or_repeater` (extends range or control), `autonomy` (autonomous or pre-programmed navigation, automatic target tracking, AI-assisted control) |

\* Rule 4 applies: record what the TCO did and the location at the source's precision. Never record units, positions or the response.

### PIRs
1. Which cartels are using UxS, and for what missions?
2. Are groups moving from commercial camera drones to FPV or weaponized systems?
3. What countries, suppliers or marketplaces are associated with procurement?
4. Where are training and assembly sites reported?
5. Which individuals or entities are reported as providing technical knowledge, parts or instruction?
6. Are groups using UxS in coordinated attacks, route security or area surveillance?
7. Are there signs of more advanced autonomy, networking, relays or multi-system operations?

## 2. Electricity theft

### Working assessment
- **Why TCOs steal power:** to cut operating costs, hide revenue-generating activity, and feed sites with large or irregular loads:
  - cannabis and other controlled-environment cultivation
  - cryptocurrency mining
  - illicit production or storage
  - compounds that hide intensive loads
- **National context:** the commonly cited figure for Mexico's electricity losses is about 10–15%, most of it non-technical and urban. Theft attributable to TCOs is a small, hard-to-measure subset of that.
- **Scale:** sites range from tens of kW (small grows or mining rigs) through hundreds of kW (warehouses) to megawatts (large sites or networks of sites).
- **Location alone proves nothing.** What matters is a site showing power, facility and behavioral anomalies together.

### Scope limit
The notes also describe how investigators find suspect sites: utility-account anomalies, feeder data, thermal screening, network traffic, and ranking facilities by mismatch. The dashboard does **not** do this. It needs non-public utility data (rule 1), and it would flag specific private properties by inference. The dashboard tracks **reported** cases: raids, investigations, prosecutions and CFE or official statements.

### Grid interactions, indicators and municipal assessments (ADR 0014, proposed 2026-11-22)
Owner judgment: few articles say outright that electricity is being stolen, so theft is usually an inference from a series of reports. Collection is widened in three layers, each stored and shown under its own label. The scope limit above still applies to all three.

1. **Reported grid interactions.** Criminal interaction with the electrical grid, with theft as one kind. Every kind needs a source linking it to criminal activity.

   | Kind | What counts |
   |---|---|
   | `theft` | the reported cases above, including illegal hookups described in other words |
   | `deliberate_outage_or_sabotage` | a group cuts power, burns a substation or downs towers |
   | `attack_on_utility_workers` | utility crews attacked, kidnapped or threatened (recorded by role, as victims) |
   | `extortion_or_service_control` | a group charges for, rations or controls power; extortion of the utility or its contractors |
   | `infrastructure_theft` | transformer, cable or copper theft the source ties to a criminal group |
   | `utility_withdrawal` | the utility or its contractors suspend work or service citing insecurity |

2. **Indicators.** Reported facts that suggest theft without claiming it. They never make a record a theft case.

   | Indicator | What counts |
   |---|---|
   | `mining_equipment_seized` | crypto-mining equipment found in a raid or seizure |
   | `high_load_site` | a grow, lab or compound reported with heavy electrical equipment (lights, air conditioning, generators, refrigeration) |
   | `outage_in_contested_area` | repeated or unexplained outages the source places where a criminal group operates |
   | `utility_insider_reported` | a utility employee reported as linked to a criminal group, with no theft claim |
   | `fuel_theft` | fuel theft by a criminal group (pipeline taps, huachicol), never fuel smuggling. Owner judgment: the networks that tap pipelines also tap the grid. Fuel theft is still not electricity theft. |

3. **Municipal assessments.** When a municipality has at least two layer 1 or 2 records from at least two independent sources within 12 months, an analytic step may write an assessment in estimative language that cites every record. The unit is the municipality. An assessment never names, locates or ranks a property, address or account, and it is shown as an assessment, not a finding.

Owner decisions (2026-11-22, ADR 0014): all six kinds sit under IR 9; all five indicators are kept; the layer 3 trigger is two records from two independent sources within 12 months.

### Categories used in extraction
| Dimension | Values |
|---|---|
| Method | `meter_bypass`, `illegal_line_connection`, `transformer_or_feeder_tampering`, `insider_facilitation`, `unknown` |
| Powered activity | `crypto_mining`, `cultivation`, `drug_lab`, `warehouse_or_storage`, `refrigeration`, `communications`, `residential_compound`, `other` |
| Facilitator (as reported) | `utility_employee`, `contractor`, `electrician`, `official`, `property_manager`, `none_reported` |
| Scale (as reported) | the source's kW, MW or equipment count, never estimated |

### PIRs
1. Which criminal organizations or facilitators are implicated in electricity theft?
2. What methods are used to bypass or manipulate electrical infrastructure?
3. What types of facilities are being powered?
4. Is the theft linked to crypto mining, cultivation, illicit manufacturing or logistics?
5. Are utility workers, contractors, officials or businesses reported as facilitating it?
6. What is the geographic concentration and operational scale?
7. Are methods becoming more sophisticated or more widespread?

## 3. Search taxonomy (Spanish and English)
These terms drive GDELT and search-API queries and the local filter.

- **UxS:**
  - dron, drones, vehículo aéreo no tripulado, aeronave no tripulada, sistema no tripulado
  - UAS, UAV, FPV, cuadricóptero, hexacóptero
  - dron artesanal, dron modificado, dron armado, dron explosivo
  - drone, unmanned system, unmanned aircraft, loitering munition, remote-controlled aircraft
- **Criminal context:**
  - cártel, cartel, organización criminal, grupo criminal, célula
  - sicarios, halcones, vigilancia, convoy, emboscada, ataque aéreo
  - explosivo, atentado, frontera, laboratorio, campamento, ruta, plaza
  - tráfico, contrabando, secuestro, extorsión, vigilancia aérea
- **Procurement and training:**
  - importación, decomiso, aseguramiento, compra, adquisición, proveedor
  - piezas, componentes, baterías, motores, controlador, circuito
  - armado, ensamblaje, capacitación, entrenamiento, operador, técnico
  - electrónica, soldadura, taller, proveedores extranjeros, instructor extranjero
- **Energy theft:**
  - robo de energía, robo de luz, electricidad clandestina, conexión clandestina
  - diablito, alteración de medidor, bypass, medidor manipulado
  - toma ilegal, conexión ilegal, transformador, cableado clandestino, infraestructura eléctrica
- **Utility context:**
  - CFE, Comisión Federal de Electricidad, tarifa, acometida, subestación, alimentador
  - red eléctrica, baja/media/alta tensión, carga eléctrica, consumo irregular
  - reconexión, fraude energético
- **Activities powered by theft:**
  - minería de criptomonedas, bitcoin, criptomonedas, granja de minería
  - centro de datos, servidor, cultivo indoor, invernadero
  - laboratorio clandestino, refrigeración, almacén
  - planta clandestina, producción ilegal, manufactura ilícita
- **Facilitation:**
  - corrupción, soborno, empleado de CFE, contratista, funcionario
  - complicidad, intermediario, facilitador
  - empresa fantasma, prestanombre, empresa de fachada

## 4. Indicator candidates (IR 7; ADR 0015)
Owner judgment: this section records the indicators the owner has promoted from the emerging-pattern Candidates page. A candidate is what the detectors and the weekly analytic notes surface; it becomes an indicator only when the owner writes it here. An entry is the owner's judgment about what to watch for. It is not a finding, and the records it cites are the reports that prompted it, shown as reported.

**How an entry is used.** Promoting a candidate can change any of:
- extraction: a new category value or indicator, under a new prompt version (ADR 0014's three-run comparison first);
- search: new terms in `data/reference/search_queries.yaml` (ADR 0010 amendment 5);
- alerts: a Phase 5 alert rule.

The entry says which apply. Until those changes are made and tested, the entry has no effect on stored records.

**Entry format.**

| Field | What it holds |
|---|---|
| ID | `IC-NNN`, never reused |
| Promoted | Date the owner promoted it |
| IR and section | e.g. IR 8, §1 Procurement and training |
| Indicator | The owner's wording: what, observed where, suggests what |
| Prompted by | Record IDs (events, documents) and the candidate's ID on the Candidates page |
| Changes | Extraction, search and alert changes it calls for, with their status |
| Status | `active`, `watch` (kept, no changes yet) or `retired` (with the date and reason) |
| Review | Date to reconsider it |

**Log.** No entries yet.

| ID | Promoted | IR and section | Indicator | Prompted by | Changes | Status | Review |
|---|---|---|---|---|---|---|---|
