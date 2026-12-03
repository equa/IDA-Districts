## ADDED Requirements

### Requirement: Opening the sub-models of a network model
"Open network model" SHALL open the network model of a version with one sub-model directly in IDA Districts. With more than one sub-model it SHALL show a dialog listing them (none checked, with "check all"), and SHALL open every checked sub-model; with none checked it SHALL refuse with "Please select one or more submodels!".

#### Scenario: One sub-model
- **WHEN** the version's network model has one sub-model
- **THEN** it opens without a dialog

#### Scenario: Two sub-models
- **WHEN** the network model has two sub-models and both are checked in the dialog
- **THEN** both open in IDA Districts

#### Scenario: None checked
- **WHEN** the dialog is confirmed with no sub-model checked
- **THEN** the message "Please select one or more submodels!" appears and nothing opens
