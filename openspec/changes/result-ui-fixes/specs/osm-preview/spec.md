## ADDED Requirements

### Requirement: OSM preview with and without a connection
When the import tab opens, the plugin SHALL check the OSM tile server with one request of at most 2 s through the QGIS network access manager. If the server answers, the preview SHALL show the OSM map of the canvas extent as before. If it does not answer or the tile layer is invalid, the preview SHALL show the text "OSM preview not available offline", and the plugin SHALL push no message and raise no exception.

#### Scenario: Offline
- **WHEN** the tile request fails and the import tab is opened
- **THEN** the preview shows "OSM preview not available offline" and no message or exception appears

#### Scenario: Online
- **WHEN** the tile request succeeds and the import tab is opened
- **THEN** the preview shows the rendered OSM map
