# Spec Delta

## MODIFIED Requirements

### Requirement: Dispatch policy per source

Each source SHALL declare, with its other settings in the source catalog, the ordered
list of actions to run after a request is captured. An action is of type `email` or
`notification`. A source MAY declare no action. The application MUST NOT start when an
action references an unknown template, misses a parameter its template requires, or is
a `notification` action while no notification destination is configured.

#### Scenario: Source with an email action

- **WHEN** the source `example-signup` declares one action of type `email` with template
  `welcome` and an `link_url`
- **THEN** every request captured from `example-signup` triggers that email action

#### Scenario: Source with an email and a notification action

- **WHEN** a source declares an `email` action then a `notification` action
- **THEN** every request captured from that source triggers both, the email first

#### Scenario: Source without action

- **WHEN** a source declares no action
- **THEN** captured requests trigger nothing and the submission answers `201`

#### Scenario: Action name shared by two sources

- **WHEN** two sources declare an action with the same name
- **THEN** building the application MUST fail and name the action, because the cooldown
  looks up past attempts by action name

#### Scenario: Misconfigured action

- **WHEN** an `email` action references a template that does not exist, or the
  `welcome` template is used without the `link_url` parameter
- **THEN** building the application MUST fail and name the source and the action

#### Scenario: Notification action without destination

- **WHEN** a source declares a `notification` action and no notification destination
  is configured
- **THEN** building the application MUST fail and name the source and the action
