## ADDED Requirements

### Requirement: Same row in the layers and the lists
Where several rows of an element have the same utilisation (same fatigue utilisation, same displacement of a pad node), the envelope SHALL take the row with the lowest id, in the layers and in the lists of the results dialog alike, so that a row of the dialog always finds its feature on the map.

#### Scenario: Equal utilisation in heat-up and reheat
- **WHEN** an element has the same highest utilisation in the steps heat-up and reheat and the user clicks its pipe in the dialog
- **THEN** the envelope layer and the list hold the same row of the element and the click selects one feature
