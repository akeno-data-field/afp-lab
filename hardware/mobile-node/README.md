# AFP Mobile Node / 移動局の機構設計

**Tapered Back Design — Rev.0.2-P1 (power packaging review)**  
Akeno Data Experimental Field · 2026-12-04

![Power packaging comparison](AFP_Mobile_Node_Power_Layout/power_layout_review.png)

## Purpose / 目的

A compact, standalone field terminal based on Cardputer Adv and Cap LoRa 1262 (SX1262/GNSS), for radio field surveys and mobile messaging. Reuse commercial hardware; integrate a protective frame, replaceable 18650, USB-C charging, downward-accessible GoPro-compatible mount, folding stand and sensor attachment points into a tapered back. Standardize attachment points, not the sensor's measurement environment. PLA-CF is a candidate for the prototype mount, based on prior user experience, not validation of this design.

市販端末を活用し、傾斜背面に交換式18650・USB-C充電・下方開放のGoProマウント・収納式スタンド・センサー固定点を統合する。通信互換性、実際の電源配線、耐候性・耐熱性・走行時の強度は未検証。外付けE220-JPの機構配置はこのCADの対象外。

## Current design records / 現行設計資料

| Record | Status / 用途 | Files |
| --- | --- | --- |
| Rev.0.2-P1 | Latest power packaging review; A compact and B JST-priority variants. No fabrication release. / 最新電源配置レビュー、印刷用STL未確定 | [Design](AFP_Mobile_Node_Power_Layout/README.md) · [A GLB](AFP_Mobile_Node_Power_Layout/assembly_power_review.glb) · [B GLB](AFP_Mobile_Node_Power_Layout/jst_priority/assembly_power_review.glb) · [A CAD source](AFP_Mobile_Node_Power_Layout/build_model.py) · [B CAD source](AFP_Mobile_Node_Power_Layout/jst_priority/build_model.py) |
| Rev.0.2-P0 | Earlier mechanical baseline; inert fit and handling print only. / 無通電の嵌合・操作性試作印刷専用 | [Design](AFP_Mobile_Node_Rev0_2_Prototype/README.md) · [Print trial](AFP_Mobile_Node_Rev0_2_Prototype/PRINT_TRIAL.md) · [STL files](AFP_Mobile_Node_Rev0_2_Prototype/prototype_stl/) · [3D assembly](AFP_Mobile_Node_Rev0_2_Prototype/assembly_oem_review.glb) |

P1 uses the same candidate power components as the fixed node (BQ25185, TPS61023, 1S 18650, NTC). Both variants maintain width and maximum depth; B reserves more room for JST leads. Neither is a powered wiring or production release. A/B selection depends on measured holder, connector and cable dimensions. P0 is intentionally retained as an inert mechanical print baseline, not a P1 print set. The GoPro proxy clears the sampled -45 to +30 degree angles; interference at +45 degrees remains and no enlargement of the range is planned solely to eliminate that interference. Actual mount, fasteners, stand stability, electrical protection, RF and environmental tests remain required.

P1は固定局と同じ電源部品を用い、幅と最大厚を維持した2案。実部品の採寸により最終案を選択する。GoProの大角度側の干渉解消のためだけの再設計は行わない。実際のマウント・ネジ・振動・スタンド安定性・電源の安全性は別途検証する。P1で通電試作や自転車への装着はまだ行わない。

## Next gate / 次の確認

Measure actual battery holder, connectors and lead bend clearance; bench-test the 1S supply with the measured Cardputer load; finalize board retention, insulation, USB access, strain relief and stand stop; export updated fabrication meshes only after review. See [Field Engineering](../../docs/field-engineering.md) and [physical implementation](../../docs/physical-implementation.md).

## Reproduction and attribution / 再現・出典

The CAD sources and geometry checks are in the two design directories above. Optional CAD tools are independent of the AFP simulation dependencies. Original M5Stack STL is not bundled; obtain it from [M5Stack M5_Hardware: Cardputer Mesh Kit Structures](https://github.com/m5stack/M5_Hardware/tree/master/Products/K152_Cardputer_Mesh_Kit/Structures) (Git blob `e6e3af2430adea272dfa37ae62de921dc61bc222`). The GLB review models and derived previews include or depict manufacturer geometry. M5Stack's MIT notice is preserved in [THIRD_PARTY_M5STACK_LICENSE.txt](THIRD_PARTY_M5STACK_LICENSE.txt). Original AFP contributions follow the repository license. No manufacturer's endorsement is implied.
