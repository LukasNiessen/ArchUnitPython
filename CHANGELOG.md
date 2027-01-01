# [2.1.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v2.0.0...v2.1.0) (2027-01-01)


### Bug Fixes

* check the project roots before analysing them ([db5249c](https://github.com/LukasNiessen/ArchUnitPython/commit/db5249c60ec54f51eb5c410e1f14e8f3e41b7cad))
* keep the .archignore of every root that contains a file ([e813b43](https://github.com/LukasNiessen/ArchUnitPython/commit/e813b43f2f5de42a5f042c01d320d47380fc51a0))
* pick each transitive chain by distance and never end it at its start ([2a01fd7](https://github.com/LukasNiessen/ArchUnitPython/commit/2a01fd7c61a0129c582d1b05efeb3c1002fafdcd))
* raise a UserError for an import that two source roots can satisfy ([7b092c9](https://github.com/LukasNiessen/ArchUnitPython/commit/7b092c981a4baa535f8416f936d73a3e15eb8d3a))
* report one chain per checked file in transitive rules ([c683c7a](https://github.com/LukasNiessen/ArchUnitPython/commit/c683c7a3b67cb95af9da7cab812647f4641ed528))


### Features

* add rules on transitive file dependencies ([3260eb5](https://github.com/LukasNiessen/ArchUnitPython/commit/3260eb56e940320fe1d56b36580f6507d2ac9b13))
* analyse several source roots as one project ([7545827](https://github.com/LukasNiessen/ArchUnitPython/commit/7545827e9c88959d6d426fb5bd294d332eb7fd25))


### Performance Improvements

* match the files of a transitive search once, not on every visit ([ce9c7c1](https://github.com/LukasNiessen/ArchUnitPython/commit/ce9c7c161737bbf0df6fb1aacd4ea279340e464b))

# [2.0.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.9.3...v2.0.0) (2027-01-01)


### Bug Fixes

* count files that allow_unparsable_files skips as selected ([b525366](https://github.com/LukasNiessen/ArchUnitPython/commit/b525366b4d736ca26769936f23cbedf6495d6f5c))
* fail rules whose patterns match nothing instead of passing them ([26a195f](https://github.com/LukasNiessen/ArchUnitPython/commit/26a195fef88442e27f093ead9fc888f6d2460ad1))
* give globs globstar semantics so folder patterns select their files ([81c4ad3](https://github.com/LukasNiessen/ArchUnitPython/commit/81c4ad3095831a08d27cda82703e6b472598af17))
* ignore case in .archignore path patterns where name patterns do ([52f54aa](https://github.com/LukasNiessen/ArchUnitPython/commit/52f54aa0d4e5214dabbfa3b62157fec717716268))
* ignore parser warnings so valid files are not reported as unparsable ([e26b5e4](https://github.com/LukasNiessen/ArchUnitPython/commit/e26b5e4c8824432bae841d20df558356de4085c1))
* keep the warning filters intact when several threads parse ([e7eddd8](https://github.com/LukasNiessen/ArchUnitPython/commit/e7eddd80cd5b2dea4aee6fc0700322c23376b5c2))
* match .archignore paths with the glob syntax of rules ([521aff2](https://github.com/LukasNiessen/ArchUnitPython/commit/521aff24a363e71b399970e0e6c1d2949d1b3535))
* match external module patterns by whole dotted names ([8755734](https://github.com/LukasNiessen/ArchUnitPython/commit/8755734422b2e251ea90a0831fed23d192f4c260))
* report files that do not parse instead of skipping them ([cdc2ad4](https://github.com/LukasNiessen/ArchUnitPython/commit/cdc2ad44c00f948a2ce0861fdc2e5b47a52236be))
* resolve `from package import module` to the module by default ([1d13e1b](https://github.com/LukasNiessen/ArchUnitPython/commit/1d13e1b134c3b29c2a0e3040c771f11d03d46087))
* suggest allow_unparsable_files for older Python versions only ([a72639d](https://github.com/LukasNiessen/ArchUnitPython/commit/a72639d6f6e092cd8a4f3e8fb426a47f87029e46))


### Documentation

* add upgrade notes for 2.0 ([1492876](https://github.com/LukasNiessen/ArchUnitPython/commit/1492876f5ff68d04a37ad2bc03cc6534287df5b7)), closes [#70](https://github.com/LukasNiessen/ArchUnitPython/issues/70)


### Features

* allow the standard library in external module rules with or_standard_library() ([5f27189](https://github.com/LukasNiessen/ArchUnitPython/commit/5f27189a8b9838d52104e0ca71b128d5b46512e0))
* skip files that do not parse with CheckOptions(allow_unparsable_files=True) ([1288b95](https://github.com/LukasNiessen/ArchUnitPython/commit/1288b95bcd481a1885a71915ff25f41135e4c7d0))


### BREAKING CHANGES

* rules that passed on code that breaks them now fail. Globs
use globstar semantics, in rules and in `.archignore`: `**` matches any
number of folders, `*`, `?` and `[...]` stay within one, and a glob matches
at a folder boundary. `from package import module` is a dependency on the
module, not on `package/__init__.py`. External module patterns match whole
dotted names. Files that do not parse fail the rules that check them;
`CheckOptions(allow_unparsable_files=True)` skips them. A pattern that
matches nothing fails the rule as an empty test, the target of a
`should_not()` rule included, and undefined layers and missing project paths
raise `UserError`. The README section "Upgrading From 1.x" says how to update
rules.

## [1.9.3](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.9.2...v1.9.3) (2027-01-01)


### Bug Fixes

* distinguish sibling paths during import resolution ([f4623bf](https://github.com/LukasNiessen/ArchUnitPython/commit/f4623bf593dbb0536bc354b659872f13c8cab4e2)), closes [#62](https://github.com/LukasNiessen/ArchUnitPython/issues/62)
* keep except* blocks when pruning the syntax tree ([b29eab4](https://github.com/LukasNiessen/ArchUnitPython/commit/b29eab47d4fbb4e560c5b07b4b0f8dd7a6c5fd83)), closes [#77](https://github.com/LukasNiessen/ArchUnitPython/issues/77)
* keep sibling folders external with extended dependencies too ([34bae60](https://github.com/LukasNiessen/ArchUnitPython/commit/34bae6091a474ea4410974c7ecf6e24169d633cb))


### Performance Improvements

* prune inert AST nodes when finding imports ([2608a85](https://github.com/LukasNiessen/ArchUnitPython/commit/2608a85fa517ca2f2840b416b6f06e7bd497548a)), closes [#61](https://github.com/LukasNiessen/ArchUnitPython/issues/61) [#60](https://github.com/LukasNiessen/ArchUnitPython/issues/60)
* reuse absolute import resolutions within extraction session ([cc1adf0](https://github.com/LukasNiessen/ArchUnitPython/commit/cc1adf0e72757ae99b262efb8c9dac3bd01dba14)), closes [#62](https://github.com/LukasNiessen/ArchUnitPython/issues/62)

## [1.9.2](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.9.1...v1.9.2) (2027-01-01)


### Bug Fixes

* classify imports in except* ImportError blocks as conditional ([2d9c2e0](https://github.com/LukasNiessen/ArchUnitPython/commit/2d9c2e05a3d3c9f56d0efe894318290bab25cc0c)), closes [#63](https://github.com/LukasNiessen/ArchUnitPython/issues/63)

## [1.9.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.9.0...v1.9.1) (2026-12-27)


### Bug Fixes

* list the package as Production/Stable on PyPI ([e2a7e73](https://github.com/LukasNiessen/ArchUnitPython/commit/e2a7e734e07c96fe8d38d453323c70d8e638a94e))

# [1.9.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.8.1...v1.9.0) (2026-12-21)


### Features

* explain failing architecture rules to people and coding agents ([4636f00](https://github.com/LukasNiessen/ArchUnitPython/commit/4636f00aec288c27c365b5e546c1182f761e198d))
* make the new dependency detection opt-in ([4fed229](https://github.com/LukasNiessen/ArchUnitPython/commit/4fed229ee2c8f422d30c4a2d762ab7ed8c26e570))

## [1.8.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.8.0...v1.8.1) (2026-10-06)


### Bug Fixes

* preserve diagnostics in selective extraction when merging main ([72fb440](https://github.com/LukasNiessen/ArchUnitPython/commit/72fb440cd5038ec091e5846d1042fae46b6a809b))


### Performance Improvements

* cache dependency filter matches per check ([a0800fa](https://github.com/LukasNiessen/ArchUnitPython/commit/a0800fa40a00630f0eff7b525cd5d6d07eec185e))
* parse only selected sources for file dependency rules ([0e3f261](https://github.com/LukasNiessen/ArchUnitPython/commit/0e3f261f4dfdb2ef1655412cc79fe3e157e2d9b1))
* skip directory-only excludes for Python files ([1a6d5ed](https://github.com/LukasNiessen/ArchUnitPython/commit/1a6d5ed14f01a0ca2b4bb81e9055dce46e36dd21))
* skip redundant leading glob stars during search ([27f14e8](https://github.com/LukasNiessen/ArchUnitPython/commit/27f14e8215217f0091c5239f29cde13e07b8470e))
* walk parsed syntax trees once per file ([2f7efbf](https://github.com/LukasNiessen/ArchUnitPython/commit/2f7efbfbbdbdb115639bad58d1581e5e55961ba1))

# [1.8.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.7.0...v1.8.0) (2026-09-30)


### Features

* add detailed per-check inspection and styled reports ([#65](https://github.com/LukasNiessen/ArchUnitPython/issues/65)) ([ab0f9ef](https://github.com/LukasNiessen/ArchUnitPython/commit/ab0f9efb71c90712366490121e82c09b112a5d06))

# [1.7.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.6.1...v1.7.0) (2026-09-13)


### Bug Fixes

* preserve mixed namespace import targets ([489624b](https://github.com/LukasNiessen/ArchUnitPython/commit/489624b4de5465847f6e83106cbe0a398a7c1e8e))


### Features

* resolve namespace package submodule imports ([86c53e6](https://github.com/LukasNiessen/ArchUnitPython/commit/86c53e619ad25dfcdfb109de4593967d3d5603a6))

## [1.6.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.6.0...v1.6.1) (2026-09-13)


### Bug Fixes

* **deps:** bump the actions-updates group across 1 directory with 5 updates ([7a0785f](https://github.com/LukasNiessen/ArchUnitPython/commit/7a0785fddfed6c14eb1a245e34e6be2ea949f78d))

# [1.6.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.5.0...v1.6.0) (2026-09-12)


### Bug Fixes

* preserve package targets for relative imports ([09c9d19](https://github.com/LukasNiessen/ArchUnitPython/commit/09c9d199dec095aaa60be227bfd7b5c2b7ffb107))
* preserve relative conditional import targets ([0ae22bb](https://github.com/LukasNiessen/ArchUnitPython/commit/0ae22bbed008c39f39b80ac6428fa1207115a394))


### Features

* classify conditional imports ([5f0f600](https://github.com/LukasNiessen/ArchUnitPython/commit/5f0f600e02d82249e0735738b43cc75317eff790))

# [1.5.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.4.0...v1.5.0) (2026-07-18)


### Features

* load common rules from config ([c7c968a](https://github.com/LukasNiessen/ArchUnitPython/commit/c7c968af20e929f7e7a2372275eaa7e26cb38e5f))

# [1.4.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.3.0...v1.4.0) (2026-07-18)


### Bug Fixes

* clarify metadata and exclude messages ([999bb68](https://github.com/LukasNiessen/ArchUnitPython/commit/999bb689594ff613b5f4445191509bcdaa9a514f))
* harden archignore loading ([ae88c93](https://github.com/LukasNiessen/ArchUnitPython/commit/ae88c932ae2838cff0eabab687ac948f4920c3eb))


### Features

* support archignore exclusions ([c51c401](https://github.com/LukasNiessen/ArchUnitPython/commit/c51c40148425b08ce0257d75dd95c996d0505b00))

# [1.3.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.2.1...v1.3.0) (2026-07-05)


### Features

* add because rule rationales ([491c666](https://github.com/LukasNiessen/ArchUnitPython/commit/491c666f1f8a6ef2f5ccd782a4e4c79ed39321f6))

## [1.2.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.2.0...v1.2.1) (2026-06-28)


### Bug Fixes

* **extract_graph:** validate AST line number before range lookup ([84c9ef4](https://github.com/LukasNiessen/ArchUnitPython/commit/84c9ef4a97333ed1fa302778725ab6d5ba891574))


### Performance Improvements

* **extract_graph:** optimize file path normalization ([14b4a95](https://github.com/LukasNiessen/ArchUnitPython/commit/14b4a955576d4ee2464c8c2cceb71f28b9135198))
* **extract_graph:** replace linear search in `_in_type_checking()` with binary search ([1285b5e](https://github.com/LukasNiessen/ArchUnitPython/commit/1285b5e5ac513d7897d42b5e6c1fcb0bd83c1835))


### Reverts

* Reverted the binary search implementation in `_in_type_checking()` function. ([d06a455](https://github.com/LukasNiessen/ArchUnitPython/commit/d06a45569fdfe5eab5e6825f6046c773b66d61c7))

# [1.2.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.1.2...v1.2.0) (2026-06-27)


### Features

* add graph reporting and sponsorship links ([6d5eabc](https://github.com/LukasNiessen/ArchUnitPython/commit/6d5eabc1c1395c5bb4cf18e222ac472d33c02eb4))

## [1.1.2](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.1.1...v1.1.2) (2026-06-23)


### Bug Fixes

* fixed the duplicate key issue ([283e8e3](https://github.com/LukasNiessen/ArchUnitPython/commit/283e8e3aa959d235f331912e33a72bdbd62f3d31))
* wrap long line in extract_graph to pass ruff E501 ([f291181](https://github.com/LukasNiessen/ArchUnitPython/commit/f291181336bacdd7a913187d2d26f1125f1b2a11))

## [1.1.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.1.0...v1.1.1) (2026-05-24)


### Bug Fixes

* **deps:** bump actions/upload-pages-artifact ([a4452fc](https://github.com/LukasNiessen/ArchUnitPython/commit/a4452fce2ce9428882cf686227de9f09cb6a21b1))

# [1.1.0](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.0.1...v1.1.0) (2026-04-26)


### Bug Fixes

* linting errors ([bae7613](https://github.com/LukasNiessen/ArchUnitPython/commit/bae761376817a858a622f2320da3a4596823c891))


### Features

* add external dependencies and TYPE_CHECKING ([02b8d01](https://github.com/LukasNiessen/ArchUnitPython/commit/02b8d01b37752e5ddd815ab5c10b36f26814f438))

## [1.0.1](https://github.com/LukasNiessen/ArchUnitPython/compare/v1.0.0...v1.0.1) (2026-04-02)


### Bug Fixes

* update readme ([70ff6ad](https://github.com/LukasNiessen/ArchUnitPython/commit/70ff6ad7634a70d8539a93b3e25e31d6b75b73e3))
* update readme ([066189f](https://github.com/LukasNiessen/ArchUnitPython/commit/066189fa342a4a2b3a48b0b779013d47885a3dca))
* version bumps ([19e5eb7](https://github.com/LukasNiessen/ArchUnitPython/commit/19e5eb72cbb24f11e528d66aa6d78e491804688c))

# 1.0.0 (2026-04-02)


* feat!: rename package from archunitpy to archunitpython ([95c0b3a](https://github.com/LukasNiessen/ArchUnitPython/commit/95c0b3a0047534302f04e42c0bfca3389c9926bf))


### Bug Fixes

* **deps:** bump the actions-updates group with 7 updates ([54521e4](https://github.com/LukasNiessen/ArchUnitPython/commit/54521e492256dcd1f612f119ae03ec87a08dd0c1))
* lint issues ([d69666b](https://github.com/LukasNiessen/ArchUnitPython/commit/d69666b9cb179225d5520f696035e5ca28f2b7ff))
* pypi packaging config ([5bc8b8e](https://github.com/LukasNiessen/ArchUnitPython/commit/5bc8b8eec35b5dcdd8cb391216181963970e4e6e))
* README ([9d41438](https://github.com/LukasNiessen/ArchUnitPython/commit/9d414386245de7288ff441618f0dd56215d032ca))
* resolve all ruff lint errors ([3a349f9](https://github.com/LukasNiessen/ArchUnitPython/commit/3a349f95c686df2bfb0582bcafeeef5e109ba626))
* update README ([e3e8949](https://github.com/LukasNiessen/ArchUnitPython/commit/e3e89493bcdd3458221666cb5f7ee46dc7996a8c))


### BREAKING CHANGES

* Package import changed from `import archunitpy` to
`import archunitpython`.

Co-Authored-By: Claude Opus 4.6 (1M context) <noreply@anthropic.com>

# Changelog

All notable changes to ArchUnitPython will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- This file is automatically updated by python-semantic-release. -->

## [0.1.0] (2026-04-01)

### Features

* Initial release of ArchUnitPython
* File-level architecture rules: circular dependencies, layer dependencies, naming conventions, custom rules
* Slice-level architecture rules: PlantUML diagram validation, forbidden dependency checks
* Code metrics: 8 count metrics, 8 LCOM cohesion variants, distance metrics (abstractness, instability, zones)
* Custom metrics with arbitrary calculation and assertion logic
* HTML report export (experimental)
* Pattern matching with glob and regex support
* Testing integration: `assert_passes()` for pytest, `check()` for any framework
* Debug logging with file output
* Empty test protection
* Zero runtime dependencies
