# Third-party notices / 外部資産の出典とライセンス

The repository MIT license applies to original AFP Lab contributions, not to third-party works. This public subset excludes the original and scaled Radiation Shield meshes, the original detailed assembly .blend files, and the copied/adapted detailed manufacturer CAD. The electronic reference shapes used by the public generator are AFP dimension-only envelopes or pre-existing AFP dimension-based proxies. They are not manufacturer-certified CAD. The original fit-test STLs contain AFP mechanical parts only.

## External Radiation Shield (not distributed)

- [Sensor Radiation Shield](https://www.thingiverse.com/thing:7298081), [modestmakerman](https://www.thingiverse.com/modestmakerman/designs), upstream listing: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- The creator cites [DS18B20 Radiation Shield](https://www.instructables.com/DS18B20-Radiation-Shield/), [Jakub_Nagy](https://www.instructables.com/member/Jakub_Nagy), published 2017-05-21: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
- The upstream licensing relationship has not been resolved. No original or adapted shield meshes are redistributed here. Obtain external assets from their authors under applicable terms; this project does not grant rights to them.
- The AFP mounting fork and cradle were independently modeled from fit dimensions and are included. The private P0.1 reference used a 75% uniform scale of the upstream STLs (approximately 146.3 x 146.2 mm outer footprint); mounting fit is unverified. The public model deliberately omits the shield plates.

## Electronics references

The private reference used the following manufacturer sources. Detailed manufacturer CAD and PCB-derived meshes are replaced with dimensional envelopes in the public reference data; no manufacturer STL, STEP, or PCB artwork is included. Keep the supplied notices for provenance.

- M5Stack: [M5_Hardware](https://github.com/m5stack/M5_Hardware), [MIT notice](source/reference/m5stack-LICENSE.txt) (ATOM Lite, E220, ENV III, RTC, HUB, DLight).
- Adafruit #6091: [Adafruit_CAD_Parts](https://github.com/adafruit/Adafruit_CAD_Parts), [MIT notice](source/reference/adafruit-LICENSE.txt).
- Adafruit #4654: [Adafruit-TPS61023-PCB](https://github.com/adafruit/Adafruit-TPS61023-PCB), upstream [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Only dimensional envelope information is retained, not PCB design geometry.

No finding of license infringement or confirmation of all upstream redistribution rights is made. The exclusion is a precaution pending clarification.
