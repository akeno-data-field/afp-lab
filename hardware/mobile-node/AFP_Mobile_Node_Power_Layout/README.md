# AFP Mobile Node - Power Packaging Review (Rev.0.2-P1)

2026-12-04 / Akeno Data Field

**Layout review only. Not a replacement for Rev.0.2-P0 print files. No powered trial or bicycle mounting.**

## Purpose
Keep the fixed-node power components: Adafruit #6091 BQ25185 charger, #4654 TPS61023 MiniBoost, 1S 18650 holder and 10k NTC. Do not replace them with an integrated charger/boost board. Retain the tapered back, existing GoPro adapter, sensor points and 18650 replacement lid. Reorganize the lower electronics bay instead of stacking PCBs on the cell.

## Components and assumptions (mm)
- BQ25185 #6091: 32 x 26.3 x 7.2 (manufacturer's envelope, not individual PCB components). USB-C at lower edge, BATT/LOAD JST-PH right-angle connectors at opposite edge. The manufacturer PCB file Rev B1 shows board outline 31.75 x 25.4 and 4 mounting holes, 2.5 mm diameter, 26.67 x 20.32 spacing. Exact z position of the USB-C port and standoff heights require real measurements. The two placement variants use bounding boxes rather than full PCB models.
- TPS61023 #4654: 17.8 x 11.3 x 5.6 (manufacturer envelope, without header or wiring). Use BQ25185 LOAD to feed boost, rather than directly connecting both batteries.
- Holder reference 77 x 20.6 x 20.8; protected cell maximum assumed diameter 19.2 x length 70. Actual purchased holder and leads must be measured. Room remains 78 x 21 x 21.4 to the lid; it is not a certified holder fit.
- The NTC must sense the cell temperature, with electrically insulating attachment; exact packaging, wire gauge, protection, fuse and temperature thresholds remain to be verified.

## Comparison
| Item | P0 | P1-A (compact) | P1-B (JST priority) |
|---|---:|---:|---:|
| Width | 90 | 90 | 90 |
| Height excluding antenna, OEM | 65.04 | 66.04 | 71.04 |
| Total depth including mount | 60.93 | 60.93 | 60.93 |
| Rear flat datum Z | 24.8 | 24.8 | 24.8 |
| Lower edge rear Z | 4 | 11.5 | 11.5 |
| Battery cavity Y interval | 24..45 | 26..47 | 26..47 |
| Board to holder gap in Y | n/a | 1.4 | 6.4 |
| Stand nominal review opening | 148 deg | 120 deg | 110 deg |

P1-A: retain near-original height and revise the slope, move the cell upwards 2 mm, put the BQ25185 at lower-left in CAD coordinates and MiniBoost to its side. Cut bottom USB-C opening and lateral wire relief. The 1.4 mm gap is not sufficient to assume JST plug mating. Side breakout pads are a possible alternative, but require soldering and strain relief; do not select that alternative before component review.

P1-B: add another 5 mm at the lower end to reserve two nominal JST plug/lead keepouts of 8.1 x 6 x 7.2 mm and a shared wiring space. Local holder end reliefs and channels are included, away from lid screw positions. The 6.4 mm gap is a design allowance, not the measured mating plug length or guaranteed insertion and bend clearance. Prefer pre-crimped leads if actual parts fit. Board fixing points, insulation and cable retention are not implemented; need final CAD after measurements. Longer lower edge is a visible change, not an exact exterior match. Both variants have an increased local lower-edge thickness to fit the board and allow access to its own USB-C connector.

## Electrical layout (not a wiring release)
- 5 V USB input -> BQ25185 USB-C; BATT -> protected 18650 with appropriate holder protection/fuse/polarity; LOAD -> TPS61023 IN; TPS61023 OUT (nominal 5.2 V) -> Cardputer USB-C via a compliant 5 V USB source/cable arrangement. Grounds per manufacturer instructions. NTC on TH after appropriate jumper configuration; confirm threshold behavior from actual board and cell specification. Do not parallel 18650 with the Cardputer internal battery. Do not charge a cell below its allowed temperature.
- Bottom charging aperture is based on a nominal 12 x 8.6 mm plug-shell envelope. Actual USB-C connector height, insertion axis, plug shell and sealing require fit testing. Output cable is intended to run from the boost near the side to the Cardputer USB-C; the current side outlet is a bare-wire opening, not a validated cable/plug pass-through. Add strain relief and check routing with actual port. If USB data or another supply is attached, prevent supply contention and backfeed.
- BQ25185 shares a maximum 1 A USB input budget between system and charging; charge current setting must match cell/temperature and measured demand. Adafruit product page and guide differ on default charge setting, so inspect actual board. Six-hour safety timer; validate charging a large-capacity cell. MiniBoost output current depends on input voltage; use INA226 within its ratings and bench-test peak load, charging, thermal conditions and battery low-voltage behavior before integration.

## Geometry checks
CadQuery checks verify nominal 3D envelopes against carrier, holder and folded stand, plus nominal bottom USB plug envelope vs carrier/core/stand. P1-B includes nominal JST envelope tests. All reported designated pairs are 0 mm3 at folded and intended stand opening. Stand angle changes because the slope changes; P1-B first sampled contact near 130 deg, so a reliable stop at 110 deg and tabletop stability have NOT been designed/verified. P1-A contact begins at sampled 125 deg. GoPro mate proxy remains clear at sampled -45..+30 deg for both and collides at +45 deg as accepted in previous discussion (greater overlap in these variants); actual accessory not validated. No strength testing or continuous sweep. OEM triangle review: only intended original bottom contacts; no new OEM surface contacts in folded state. OEM STL omits antenna. Part fastening, USB port access, cable routing, enclosure heat, and RF/GNSS must be validated separately. The generic board_keepout in code is historical only; not used in service layout.

## Files
- `build_model.py` / `jst_priority/build_model.py`: parametric review geometry, A/B. Generate individual STEP, assembly STEP/GLB and geometry_check.json in their folders.
- `assembly_power_review.glb` / `jst_priority/assembly_power_review.glb`: OEM shell plus internal bounding volumes. Battery and holder envelopes overlap intentionally as references. The assembly_service.step contains simplified device geometry, not OEM solids.
- `power_layout_review.png`: same-scale side comparisons and transparent-shell layout from CAD. See per-variant geometry and OEM JSON reports.
- `review_oem.py`: requires original supplied Cardputer_Mesh_Kit.stl, not bundled. Run `python review_oem.py /path/to/Cardputer_Mesh_Kit.stl assembly_folded.glb .` in each variant.
- `render_layout.py`: regenerates layout previews; comparison requires sibling AFP_Mobile_Node_Rev0_2_Prototype folder. Dependencies: cadquery, trimesh, numpy, vtk, Pillow.

Do not print this layout yet. Keep P0 for inert trial if desired. Select the final lower-edge geometry only after measuring the two JST leads, 18650 holder and both USB connectors; then update bosses, retention, stand stop, insulation, cable relief, and export revised STL.

## Sources
- https://www.adafruit.com/product/6091
- https://learn.adafruit.com/adafruit-bq25185-usb-dc-solar-lithium-ion-polymer-charger/pinouts
- https://github.com/adafruit/Adafruit-bq25185-Charger-Breakout-PCB (Rev B1 board outline and hole pattern)
- https://www.adafruit.com/product/4654
- User supplied M5Stack Cardputer_Mesh_Kit.stl (Git blob SHA e6e3af2430adea272dfa37ae62de921dc61bc222)
