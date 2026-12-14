# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.5.0] - 2026-12-14

### Added

- Add drift mcp plugin support (#123)
### Dependencies

- Update dependency boto3 to v1.43.121 (#112)
- Update dependency ruff to v0.17.3 (#113)
- Update astral-sh/setup-uv action to v10.3.3 (#115)
- Update dependency mypy to v2.4.1 (#116)
- Lock file maintenance (#114)
- Update dependency boto3 to v1.43.122 (#117)
- Update dependency boto3 to v1.43.123 (#118)
- Update dependency ruff to v0.17.4 (#122)
- Update dependency boto3 to v1.43.125 (#121)
- Update dependency zizmor to v1.32.0 (#119)
- Lock file maintenance (#120)
- Update dependency boto3 to v1.43.126 (#125)
- Update dependency boto3 to v1.44.0 (#126)
- Update dependency boto3 to v1.44.1 (#129)
- Update dependency ruff to v0.17.5 (#130)
- Update dependency boto3 to v1.44.3 (#131)
- Update actions/dependency-review-action action to v5.0.1 (#133)
- Update dependency boto3 to v1.44.6 (#132)
- Update dependency ruff to v0.17.6 (#136)
- Update dependency boto3 to v1.44.7 (#137)
- Update astral-sh/setup-uv action to v10.4.0 (#138)
- Update dependency boto3 to v1.44.9 (#139)
- Update dependency boto3 to v1.44.11 (#142)
- Update dependency zizmor to v1.33.1 (#140)
- Update dependency boto3 to v1.44.12 (#143)
- Update dependency filelock to v4.3.0 [security] (#147)
- Update astral-sh/setup-uv action to v10.4.1 (#145)
- Update dependency boto3 to v1.44.18 (#144)
- Update astral-sh/setup-uv action to v10.4.2 (#149)
- Update dependency boto3 to v1.44.19 (#151)
- Update dependency boto3 to v1.44.22 (#153)
- Update dependency ruff to v0.17.7 (#155)
### Fixed

- Quote hooks commands for claude desktop (#152)

## [1.4.0] - 2026-10-30

### Added

- Add support for other kg tools as well as no tool (#107)
### Dependencies

- Update dependency boto3 to v1.43.108 (#85)
- Update dependency boto3 to v1.43.109 (#88)
- Update actions/download-artifact digest to 9000827 (#86)
- Update actions/upload-artifact digest to cf430e0 (#87)
- Lock file maintenance (#89)
- Update dependency boto3 to v1.43.110 (#91)
- Update dependency ruff to v0.17.0 (#94)
- Update astral-sh/setup-uv action to v10.3.0 (#93)
- Update dependency boto3 to v1.43.111 (#92)
- Lock file maintenance
- Update actions/create-github-app-token digest to 64ab729
- Update dependency boto3 to v1.43.114
- Update dependency zizmor to v1.31.1 (#100)
- Update dependency ruff to v0.17.1 (#101)
- Update dependency boto3 to v1.43.116 (#103)
- Lock file maintenance (#104)
- Update astral-sh/setup-uv action to v10.3.1 (#105)
- Update dependency boto3 to v1.43.117 (#106)
- Update astral-sh/setup-uv action to v10.3.2 (#108)
- Update dependency ruff to v0.17.2 (#109)
- Update dependency boto3 to v1.43.118 (#110)
### Documentation

- Fix gh skill installation link and prerequisites (#95)
- Describe the pact-python 4.1 URL type

## [1.3.0] - 2026-10-06

### Dependencies

- Update dependency mypy to v2.4.0 (#84)
- Update dependency boto3 to v1.43.107 (#83)

## [1.0.5] - 2026-10-05

### Added

- Add asyncapi-generator skill
- Add asyncapi support to pactflow skill (#76)
- Add asyncapi support to pact coverage (#78)
### Dependencies

- Update dependency boto3 to v1.43.103 (#77)
- Update dependency boto3 to v1.43.104 (#79)
- Lock file maintenance
- Update dependency boto3 to v1.43.106
- Update dependency ruff to v0.16.10 (#82)
### Fixed

- Use --regex for ripwire route patterns

## [1.0.4] - 2026-10-01

### Added

- Expand plugin package validation
- Add asyncapi support to drfit (#73)
### Changed

- Centralize DSL generator lifecycle
### Dependencies

- Update astral-sh/setup-uv action to v10.1.0 (#68)
- Update astral-sh/setup-uv action to v10.2.0 (#71)
- Update actions/dependency-review-action action to v4.9.0 (#74)
- Update actions/dependency-review-action action to v5 (#75)
### Documentation

- Add contribution and security policies
- Update docs

## [1.0.3] - 2026-09-21

### Added

- Add agent plugins support (#57)
- Add coverage agent for pactflow (#64)
### Dependencies

- Update astral-sh/setup-uv action to v9 (#55)
- Update astral-sh/setup-uv action to v10 (#58)
- Update astral-sh/setup-uv action to v10.0.1 (#60)
- Update astral-sh/setup-uv action to v10.1.0 (#66)
### Documentation

- Add docs for pact-coverage
- Update skill docs

## [1.0.2] - 2026-07-23

### Dependencies

- Update actions/create-github-app-token digest to bcd2ba4 (#36)
- Lock file maintenance (#33)
- Lock file maintenance
- Update astral-sh/setup-uv action to v8.2.0
- Update actions/checkout action to v6.0.3
- Update actions/checkout action to v7
- Lock file maintenance
- Update astral-sh/setup-uv action to v8.3.0 (#50)
- Update astral-sh/setup-uv action to v8.3.2 (#51)
- Update actions/checkout digest to 3d3c42e (#53)
### Documentation

- Update kiro installation process
- Update link to kiro install (#45)

## [1.0.1] - 2026-05-11

### Added

- Add skill & plugin for pactflow (#8)
- Add kiro powers for pactflow (#9)
- Add codex plugin and sync between docs.pact.io (#12)
- Add python dsl support and sync pipeline (#15)
- Add dsl generation for other language sdks (#19)
### Dependencies

- Update github artifact actions (#21)
- Update actions/create-github-app-token action to v3 (#27)
- Update peter-evans/create-pull-request action to v8 (#23)
- Lock file maintenance
### Documentation

- Add claude markteplace instructions (#14)
### Other

- Add .github/renovate.json (#17)

## [1.0.0] - 2026-03-20

### Added

- Add initial skill files
- Add initial skill files
### Fixed

- Review fixes and evals for drift-testing

