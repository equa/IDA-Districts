## ADDED Requirements

### Requirement: Project created from a sample without results
"Create project" SHALL offer only the project name and the sample, without load options. The new project SHALL contain the sample's tables, templates and files, without database results, `.prn` files and the folders `invoked_customers` and `invoked_energy_plants`.

#### Scenario: Dialog
- **WHEN** the "Create project" dialog opens
- **THEN** it shows the name field, the sample choice and the buttons, and no checkbox

#### Scenario: Content
- **WHEN** a project is created from a sample that has database results, `.prn` files and invoked folders
- **THEN** the new project has no result tables, no `.prn` file and no invoked folder
