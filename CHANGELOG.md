# Changelog

All notable changes to this project are listed here. This file is made from the commit messages
with [git-cliff](https://git-cliff.org); do not edit it by hand.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.5](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.5) - 2026-12-26

### Features

- open datasets on the Hugging Face Hub with --repo-id ([#24](https://github.com/tetsugo02/lazylerobot/pull/24)) ([`2d6f70a`](https://github.com/tetsugo02/lazylerobot/commit/2d6f70ab3f4472b20fc2c657672af71ba71498b5))

### Documentation

- show a real robot in the demo ([#25](https://github.com/tetsugo02/lazylerobot/pull/25)) ([`7480a63`](https://github.com/tetsugo02/lazylerobot/commit/7480a638b38f1e9031b17ee3ea1a58b7605549a7))
- say what it is for, and how it compares with LeRobot's own tools ([#23](https://github.com/tetsugo02/lazylerobot/pull/23)) ([`df292b6`](https://github.com/tetsugo02/lazylerobot/commit/df292b6fed7a26d00da9f4ea6e33b693d1bae8f2))

## [0.2.4](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.4) - 2026-12-26

### Features

- open and save datasets on another computer over SSH ([#21](https://github.com/tetsugo02/lazylerobot/pull/21)) ([`cd669e9`](https://github.com/tetsugo02/lazylerobot/commit/cd669e967e0d97ae30ef8dc9ee20f7758e463095))

## [0.2.3](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.3) - 2026-12-26

### Features

- **tui**: look for a dataset after starting, and open one after the other ([#19](https://github.com/tetsugo02/lazylerobot/pull/19)) ([`a1a71c8`](https://github.com/tetsugo02/lazylerobot/commit/a1a71c8a9b91c114f80c99c99b52b91a55118d9f))

## [0.2.2](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.2) - 2026-12-26

### Features

- **tui**: filter the episodes with a condition in SQL ([#15](https://github.com/tetsugo02/lazylerobot/pull/15)) ([`b5a298a`](https://github.com/tetsugo02/lazylerobot/commit/b5a298a504dd439102320b6610f3f3c996a046ab))
- **editing**: flag bad starts and ends, and trim many episodes at once ([#13](https://github.com/tetsugo02/lazylerobot/pull/13)) ([`05aac37`](https://github.com/tetsugo02/lazylerobot/commit/05aac3766fb5600bd86210042c5d459d838dbc92))

### Bug Fixes

- **tui**: do not overload the connection from inside tmux ([#14](https://github.com/tetsugo02/lazylerobot/pull/14)) ([`e828245`](https://github.com/tetsugo02/lazylerobot/commit/e8282451cbdfa75b4f20888da6f3f41abcf93fd0))
- **saving**: take trimmed frames out of the video files ([#11](https://github.com/tetsugo02/lazylerobot/pull/11)) ([`2885de9`](https://github.com/tetsugo02/lazylerobot/commit/2885de9b39d06cd46e5b8b314785e8f7949ed5b1))

### Performance

- **tui**: play and switch episodes smoothly over SSH ([#12](https://github.com/tetsugo02/lazylerobot/pull/12)) ([`f428ec7`](https://github.com/tetsugo02/lazylerobot/commit/f428ec7f0e58f037b99076c21fa67879f99bb407))

### Documentation

- add templates, a security policy and a code of conduct ([#8](https://github.com/tetsugo02/lazylerobot/pull/8)) ([`475008f`](https://github.com/tetsugo02/lazylerobot/commit/475008f8c2c6811d3c71cab04e294b54249dfc2a))

### Tests & Tuning

- start processes as the program does ([#16](https://github.com/tetsugo02/lazylerobot/pull/16)) ([`6cb730e`](https://github.com/tetsugo02/lazylerobot/commit/6cb730e0f1fcce45bd34e062dae762e64808d262))
- add a quick run with one layout of the files ([#10](https://github.com/tetsugo02/lazylerobot/pull/10)) ([`b3fe5a9`](https://github.com/tetsugo02/lazylerobot/commit/b3fe5a93a229dba0cbee23d63b4849f08ecc6fb2))
- try the screens with one dataset instead of two ([#7](https://github.com/tetsugo02/lazylerobot/pull/7)) ([`8ae61a8`](https://github.com/tetsugo02/lazylerobot/commit/8ae61a8dc0ffbe189d1b0061718696eb491407f3))

### CI & Maintenance

- do less for ordinary pull requests ([#9](https://github.com/tetsugo02/lazylerobot/pull/9)) ([`9d16a8e`](https://github.com/tetsugo02/lazylerobot/commit/9d16a8eab1e1153c478490125b326835cfa8c88d))
- run the full tests only for releases and dependencies ([#6](https://github.com/tetsugo02/lazylerobot/pull/6)) ([`8e33ed4`](https://github.com/tetsugo02/lazylerobot/commit/8e33ed4613c4c35b99a356eb897dac76be9025fa))
- run only the checks that a change needs ([`8ccdd29`](https://github.com/tetsugo02/lazylerobot/commit/8ccdd2923e29ca9ffc32d32e898a987831719017))

## [0.2.1](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.1) - 2026-12-24

### Bug Fixes

- **saving**: do not take noise in a still picture for a shifted video ([`5122271`](https://github.com/tetsugo02/lazylerobot/commit/512227133695d1a1b61dc4428fb88f0047b7b076))
- **saving**: change tasks when other episodes have none ([`5946e55`](https://github.com/tetsugo02/lazylerobot/commit/5946e55f5efbd17a228944ee41efb1024d6b80c7))
- **saving**: edit datasets that lack the description of their episodes, such as lerobot/libero ([`ad4eaf6`](https://github.com/tetsugo02/lazylerobot/commit/ad4eaf68d17cf987df99bffa99a94cebd46d3dde))
- **saving**: trim datasets with boolean features, such as next.done ([`569d843`](https://github.com/tetsugo02/lazylerobot/commit/569d84300405405ed5264a0914024e19ad9ea37e))

### Tests & Tuning

- view, edit, split and merge datasets of the LeRobot team ([`dfc3c12`](https://github.com/tetsugo02/lazylerobot/commit/dfc3c12458c3c98ba30646b02ef986c2d1bce8ca))

## [0.2.0](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.2.0) - 2026-12-24

### Breaking Changes

- **tools**: the carry_over method of plugins gets a list of source datasets, and returns nothing ([`ffa5564`](https://github.com/tetsugo02/lazylerobot/commit/ffa556490ffa8ba5bf124c65891e7e513fa0e1f6))

### Features

- **editing**: change the task of many episodes at once with T ([`10e732d`](https://github.com/tetsugo02/lazylerobot/commit/10e732d3b8cc145a664f083915e1c78cb4dc2b25))
- **tools**: merge, split and all other operations of lerobot-edit-dataset ([`ffa5564`](https://github.com/tetsugo02/lazylerobot/commit/ffa556490ffa8ba5bf124c65891e7e513fa0e1f6))

### Documentation

- describe the tools in English, Japanese and Chinese ([`57987dd`](https://github.com/tetsugo02/lazylerobot/commit/57987ddaf465aa5734ede69a1c0fee7f898a5c15))

### CI & Maintenance

- make the changelog and the release notes from the commits ([`332aba9`](https://github.com/tetsugo02/lazylerobot/commit/332aba9faa0d8e7443eb638aa3808a3a06b06548))

## [0.1.0](https://github.com/tetsugo02/lazylerobot/releases/tag/v0.1.0) - 2026-12-24

### Features

- add the terminal UI with a draggable scrub bar ([`45e895c`](https://github.com/tetsugo02/lazylerobot/commit/45e895c6a46950cd54f076c08c2cbe09cb191d22))
- decode video and draw it with the Kitty graphics protocol ([`317a1c6`](https://github.com/tetsugo02/lazylerobot/commit/317a1c680c47eed346c2085010d3a32a73b37e81))
- read, trim and save LeRobot v3.0 datasets ([`2a9c995`](https://github.com/tetsugo02/lazylerobot/commit/2a9c995db096ebbaed962a1eaffae9af36464442))

### Bug Fixes

- do not use calls that newer PyAV versions will drop ([`e89e9b9`](https://github.com/tetsugo02/lazylerobot/commit/e89e9b9cb6552bf35b99a0ed6c6695806dd8dafd))
- keep moving pictures sharp and stop block mode from crashing ([`e0c8ef3`](https://github.com/tetsugo02/lazylerobot/commit/e0c8ef3adf765291846a7d71ac094bcad3b47c1f))

### Documentation

- rework the README, translate it, and add a contribution guide ([`ec9e5fe`](https://github.com/tetsugo02/lazylerobot/commit/ec9e5fea2d70607f3581b794cbddf7054ea4c468))
- add a documentation site in English, Japanese and Chinese ([`828b512`](https://github.com/tetsugo02/lazylerobot/commit/828b512af82284b6bcd976cfec49bde4b6235eee))
- add README, demo, changelog and CI ([`7c86fce`](https://github.com/tetsugo02/lazylerobot/commit/7c86fce9da2fe7933a6c1b7a4007acf439918f53))

### Tests & Tuning

- do not depend on how fast the machine plays ([`6e91705`](https://github.com/tetsugo02/lazylerobot/commit/6e91705e5320365b69b05516cf8afe67dfdbe4f4))

### CI & Maintenance

- release to PyPI with trusted publishing ([`8c2f4f0`](https://github.com/tetsugo02/lazylerobot/commit/8c2f4f039b2895959e4eed0ca714a3e68a74ec27))
- test on Python 3.12 to 3.14 and publish a badge for each ([`9f623e7`](https://github.com/tetsugo02/lazylerobot/commit/9f623e76935af65e2e50ce9ecf94813a0b1c362b))
- link the repository from the package metadata ([`8d9faf2`](https://github.com/tetsugo02/lazylerobot/commit/8d9faf2320eb402ac05fcba91cc1e8cce22a0cfc))


