# ========================================================================================
# Copyright 2025 IHP PDK Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# ========================================================================================

from __future__ import annotations

import time
from collections.abc import Mapping

from ihp_sg13g2 import layout, logger
from rule_decks import run_support
from rule_decks.perf_logging import layer_count

logger.info("Register layer definitions.")

total_polygons = 0

# Registry of every polygon layer by name. Rule Seal.l (sealring) iterates all
# drawing layers through this instead of re-parsing this file's source text.
_LAYER_DEFS: dict[str, tuple[str, int, int]] = {}
_LAYER_CACHE: dict[str, object] = {}
_POLYGON_LAYER_NAMES: list[str] = []


class _PolygonLayers(Mapping):
    def __iter__(self):
        return iter(_POLYGON_LAYER_NAMES)

    def __len__(self):
        return len(_POLYGON_LAYER_NAMES)

    def __getitem__(self, name):
        if name not in _POLYGON_LAYER_NAMES:
            raise KeyError(name)
        return _load_layer(name)

    def values(self):
        for name in _POLYGON_LAYER_NAMES:
            yield _load_layer(name)


LAYERS: Mapping = _PolygonLayers()


def read_layer_shapes(get_shapes, layer, data_type, name):
    global total_polygons

    start = time.time()
    shapes = get_shapes(layer, data_type)
    elapsed = time.time() - start
    # A count only when switched on (layer_count): "-" otherwise, and the
    # running total then counts nothing.
    shape_count = layer_count(shapes)

    logger.info(f"{name} has {shape_count} polygons (loaded in {elapsed:.3f}s)")
    if isinstance(shape_count, int):
        total_polygons += shape_count

    return shapes


def polygon_layer(layer, data_type, name):
    _LAYER_DEFS[name] = ("read_layer", layer, data_type)
    if name not in _POLYGON_LAYER_NAMES:
        _POLYGON_LAYER_NAMES.append(name)
    return None


def label_layer(layer, data_type, name):
    _LAYER_DEFS[name] = ("read_labels", layer, data_type)
    return None


def _load_layer(name):
    if name in _LAYER_CACHE:
        return _LAYER_CACHE[name]
    try:
        shape_kind, layer, data_type = _LAYER_DEFS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    # Through run_support: the antenna and density decks that follow in this
    # process use these same handles rather than reading the layer again.
    shapes = read_layer_shapes(
        lambda lay, dt: run_support.read_once(layout, shape_kind, lay, dt),
        layer, data_type, name,
    )
    _LAYER_CACHE[name] = shapes
    globals()[name] = shapes
    return shapes


def __getattr__(name):
    return _load_layer(name)


def read_all():
    """Read every layer this deck defines (polygons and labels), once each.

    The entrypoint calls this before the tables that use the chip run, so
    their workers share the reads. (`layout.extent` does not depend on it:
    the reference's extent is taken by probing, whatever was read.) The
    handles are the ones every later use gets: nothing is read twice.
    """
    for name in list(_LAYER_DEFS):
        _load_layer(name)


activ_drw = polygon_layer(1, 0, "activ_drw")
activ_pin = polygon_layer(1, 2, "activ_pin")
activ_mask = polygon_layer(1, 20, "activ_mask")
activ_filler = polygon_layer(1, 22, "activ_filler")
activ_nofill = polygon_layer(1, 23, "activ_nofill")
activ_opc = polygon_layer(1, 26, "activ_opc")
activ_iopc = polygon_layer(1, 27, "activ_iopc")
activ_noqrc = polygon_layer(1, 28, "activ_noqrc")

biwind_drw = polygon_layer(3, 0, "biwind_drw")
biwind_opc = polygon_layer(3, 26, "biwind_opc")

pemwind_drw = polygon_layer(11, 0, "pemwind_drw")

gatpoly_drw = polygon_layer(5, 0, "gatpoly_drw")
gatpoly_pin = polygon_layer(5, 2, "gatpoly_pin")
gatpoly_filler = polygon_layer(5, 22, "gatpoly_filler")
gatpoly_nofill = polygon_layer(5, 23, "gatpoly_nofill")
gatpoly_opc = polygon_layer(5, 26, "gatpoly_opc")
gatpoly_iopc = polygon_layer(5, 27, "gatpoly_iopc")
gatpoly_noqrc = polygon_layer(5, 28, "gatpoly_noqrc")

cont_drw = polygon_layer(6, 0, "cont_drw")
cont_opc = polygon_layer(6, 26, "cont_opc")

nsd_drw = polygon_layer(7, 0, "nsd_drw")
nsd_block = polygon_layer(7, 21, "nsd_block")

metal1_drw = polygon_layer(8, 0, "metal1_drw")
metal1_pin = polygon_layer(8, 2, "metal1_pin")
metal1_mask = polygon_layer(8, 20, "metal1_mask")
metal1_filler = polygon_layer(8, 22, "metal1_filler")
metal1_nofill = polygon_layer(8, 23, "metal1_nofill")
metal1_slit = polygon_layer(8, 24, "metal1_slit")
metal1_text = label_layer(8, 25, "metal1_text")
metal1_opc = polygon_layer(8, 26, "metal1_opc")
metal1_noqrc = polygon_layer(8, 28, "metal1_noqrc")
metal1_res = polygon_layer(8, 29, "metal1_res")
metal1_iprobe = polygon_layer(8, 33, "metal1_iprobe")
metal1_diffprb = polygon_layer(8, 34, "metal1_diffprb")

passiv_drw = polygon_layer(9, 0, "passiv_drw")
passiv_pin = polygon_layer(9, 2, "passiv_pin")
passiv_sbump = polygon_layer(9, 36, "passiv_sbump")
passiv_pillar = polygon_layer(9, 35, "passiv_pillar")
passiv_pdl = polygon_layer(9, 40, "passiv_pdl")

metal2_drw = polygon_layer(10, 0, "metal2_drw")
metal2_pin = polygon_layer(10, 2, "metal2_pin")
metal2_mask = polygon_layer(10, 20, "metal2_mask")
metal2_filler = polygon_layer(10, 22, "metal2_filler")
metal2_nofill = polygon_layer(10, 23, "metal2_nofill")
metal2_slit = polygon_layer(10, 24, "metal2_slit")
metal2_text = label_layer(10, 25, "metal2_text")
metal2_opc = polygon_layer(10, 26, "metal2_opc")
metal2_noqrc = polygon_layer(10, 28, "metal2_noqrc")
metal2_res = polygon_layer(10, 29, "metal2_res")
metal2_iprobe = polygon_layer(10, 33, "metal2_iprobe")
metal2_diffprb = polygon_layer(10, 34, "metal2_diffprb")

baspoly_drw = polygon_layer(13, 0, "baspoly_drw")
baspoly_pin = polygon_layer(13, 2, "baspoly_pin")

psd_drw = polygon_layer(14, 0, "psd_drw")

nldb_drw = polygon_layer(15, 0, "nldb_drw")

digibnd_drw = polygon_layer(16, 0, "digibnd_drw")

via1_drw = polygon_layer(19, 0, "via1_drw")

backmetal1_drw = polygon_layer(20, 0, "backmetal1_drw")
backmetal1_pin = polygon_layer(20, 2, "backmetal1_pin")
backmetal1_mask = polygon_layer(20, 20, "backmetal1_mask")
backmetal1_filler = polygon_layer(20, 22, "backmetal1_filler")
backmetal1_nofill = polygon_layer(20, 23, "backmetal1_nofill")
backmetal1_slit = polygon_layer(20, 24, "backmetal1_slit")
backmetal1_text = label_layer(20, 25, "backmetal1_text")
backmetal1_opc = polygon_layer(20, 26, "backmetal1_opc")
backmetal1_noqrc = polygon_layer(20, 28, "backmetal1_noqrc")
backmetal1_res = polygon_layer(20, 29, "backmetal1_res")
backmetal1_iprobe = polygon_layer(20, 33, "backmetal1_iprobe")
backmetal1_diffprb = polygon_layer(20, 34, "backmetal1_diffprb")

backpassiv_drw = polygon_layer(23, 0, "backpassiv_drw")

res_drw = polygon_layer(24, 0, "res_drw")

sram_drw = polygon_layer(25, 0, "sram_drw")

trans_drw = polygon_layer(26, 0, "trans_drw")

ind_drw = polygon_layer(27, 0, "ind_drw")
ind_pin = polygon_layer(27, 2, "ind_pin")
ind_text = label_layer(27, 25, "ind_text")

salblock_drw = polygon_layer(28, 0, "salblock_drw")

via2_drw = polygon_layer(29, 0, "via2_drw")

metal3_drw = polygon_layer(30, 0, "metal3_drw")
metal3_pin = polygon_layer(30, 2, "metal3_pin")
metal3_mask = polygon_layer(30, 20, "metal3_mask")
metal3_filler = polygon_layer(30, 22, "metal3_filler")
metal3_nofill = polygon_layer(30, 23, "metal3_nofill")
metal3_slit = polygon_layer(30, 24, "metal3_slit")
metal3_text = label_layer(30, 25, "metal3_text")
metal3_opc = polygon_layer(30, 26, "metal3_opc")
metal3_noqrc = polygon_layer(30, 28, "metal3_noqrc")
metal3_res = polygon_layer(30, 29, "metal3_res")
metal3_iprobe = polygon_layer(30, 33, "metal3_iprobe")
metal3_diffprb = polygon_layer(30, 34, "metal3_diffprb")

nwell_drw = polygon_layer(31, 0, "nwell_drw")
nwell_pin = polygon_layer(31, 2, "nwell_pin")

nbulay_drw = polygon_layer(32, 0, "nbulay_drw")
nbulay_pin = polygon_layer(32, 2, "nbulay_pin")
nbulay_block = polygon_layer(32, 21, "nbulay_block")

emwind_drw = polygon_layer(33, 0, "emwind_drw")
emwind_opc = polygon_layer(33, 26, "emwind_opc")

deepco_drw = polygon_layer(35, 0, "deepco_drw")
deepco_drw = polygon_layer(35, 0, "deepco_drw")

mim_drw = polygon_layer(36, 0, "mim_drw")

edgeseal_drw = polygon_layer(39, 0, "edgeseal_drw")
edgeseal_bound = polygon_layer(39, 4, "edgeseal_bound")

substrate_drw = polygon_layer(40, 0, "substrate_drw")
substrate_text = label_layer(40, 25, "substrate_text")

dfpad_drw = polygon_layer(41, 0, "dfpad_drw")
dfpad_pillar = polygon_layer(41, 35, "dfpad_pillar")
dfpad_sbump = polygon_layer(41, 36, "dfpad_sbump")

thickgateox_drw = polygon_layer(44, 0, "thickgateox_drw")

pldb_drw = polygon_layer(45, 0, "pldb_drw")

pwell_drw = polygon_layer(46, 0, "pwell_drw")
pwell_pin = polygon_layer(46, 2, "pwell_pin")
pwell_block = polygon_layer(46, 21, "pwell_block")

ic_drw = polygon_layer(48, 0, "ic_drw")

via3_drw = polygon_layer(49, 0, "via3_drw")

metal4_drw = polygon_layer(50, 0, "metal4_drw")
metal4_pin = polygon_layer(50, 2, "metal4_pin")
metal4_mask = polygon_layer(50, 20, "metal4_mask")
metal4_filler = polygon_layer(50, 22, "metal4_filler")
metal4_nofill = polygon_layer(50, 23, "metal4_nofill")
metal4_slit = polygon_layer(50, 24, "metal4_slit")
metal4_text = label_layer(50, 25, "metal4_text")
metal4_opc = polygon_layer(50, 26, "metal4_opc")
metal4_noqrc = polygon_layer(50, 28, "metal4_noqrc")
metal4_res = polygon_layer(50, 29, "metal4_res")
metal4_iprobe = polygon_layer(50, 33, "metal4_iprobe")
metal4_diffprb = polygon_layer(50, 34, "metal4_diffprb")

heattrans_drw = polygon_layer(51, 0, "heattrans_drw")

heatres_drw = polygon_layer(52, 0, "heatres_drw")

pempoly_drw = polygon_layer(53, 0, "pempoly_drw")

fbe_drw = polygon_layer(54, 0, "fbe_drw")

empoly_drw = polygon_layer(55, 0, "empoly_drw")

ldmos_drw = polygon_layer(57, 0, "ldmos_drw")

pbiwind_drw = polygon_layer(58, 0, "pbiwind_drw")

digisub_drw = polygon_layer(60, 0, "digisub_drw")

nodrc_drw = polygon_layer(62, 0, "nodrc_drw")

text_drw = label_layer(63, 0, "text_drw")

via4_drw = polygon_layer(66, 0, "via4_drw")

metal5_drw = polygon_layer(67, 0, "metal5_drw")
metal5_pin = polygon_layer(67, 2, "metal5_pin")
metal5_mask = polygon_layer(67, 20, "metal5_mask")
metal5_filler = polygon_layer(67, 22, "metal5_filler")
metal5_nofill = polygon_layer(67, 23, "metal5_nofill")
metal5_slit = polygon_layer(67, 24, "metal5_slit")
metal5_text = label_layer(67, 25, "metal5_text")
metal5_opc = polygon_layer(67, 26, "metal5_opc")
metal5_noqrc = polygon_layer(67, 28, "metal5_noqrc")
metal5_res = polygon_layer(67, 29, "metal5_res")
metal5_iprobe = polygon_layer(67, 33, "metal5_iprobe")
metal5_diffprb = polygon_layer(67, 34, "metal5_diffprb")

radhard_drw = polygon_layer(68, 0, "radhard_drw")

memcap_drw = polygon_layer(69, 0, "memcap_drw")

varicap_drw = polygon_layer(70, 0, "varicap_drw")

flash_drw = polygon_layer(71, 0, "flash_drw")

intbondvia_drw = polygon_layer(72, 0, "intbondvia_drw")

intbondmet_drw = polygon_layer(73, 0, "intbondmet_drw")

devbondvia_drw = polygon_layer(74, 0, "devbondvia_drw")

devbondmet_drw = polygon_layer(75, 0, "devbondmet_drw")

devtrench_drw = polygon_layer(76, 0, "devtrench_drw")

redist_drw = polygon_layer(77, 0, "redist_drw")

graphbot_drw = polygon_layer(78, 0, "graphbot_drw")

graphtop_drw = polygon_layer(79, 0, "graphtop_drw")

antvia1_drw = polygon_layer(83, 0, "antvia1_drw")

antmetal2_drw = polygon_layer(84, 0, "antmetal2_drw")

graphcont_drw = polygon_layer(85, 0, "graphcont_drw")

siwg_drw = polygon_layer(86, 0, "siwg_drw")
siwg_filler = polygon_layer(86, 22, "siwg_filler")
siwg_nofill = polygon_layer(86, 23, "siwg_nofill")

sigrating_drw = polygon_layer(87, 0, "sigrating_drw")

singrating_drw = polygon_layer(88, 0, "singrating_drw")

graphpas_drw = polygon_layer(89, 0, "graphpas_drw")

emwind3_drw = polygon_layer(90, 0, "emwind3_drw")

emwihv3_drw = polygon_layer(91, 0, "emwihv3_drw")

redbulay_drw = polygon_layer(92, 0, "redbulay_drw")

smos_drw = polygon_layer(93, 0, "smos_drw")

graphpad_drw = polygon_layer(97, 0, "graphpad_drw")

polimide_drw = polygon_layer(98, 0, "polimide_drw")
polimide_pin = polygon_layer(98, 2, "polimide_pin")

recog_drw = polygon_layer(99, 0, "recog_drw")
recog_pin = polygon_layer(99, 2, "recog_pin")
recog_esd = polygon_layer(99, 30, "recog_esd")
recog_diode = polygon_layer(99, 31, "recog_diode")
recog_tsv = polygon_layer(99, 32, "recog_tsv")
recog_iprobe = polygon_layer(99, 33, "recog_iprobe")
recog_diffprb = polygon_layer(99, 34, "recog_diffprb")
recog_pillar = polygon_layer(99, 35, "recog_pillar")
recog_sbump = polygon_layer(99, 36, "recog_sbump")
recog_otp = polygon_layer(99, 37, "recog_otp")
recog_pdiode = polygon_layer(99, 38, "recog_pdiode")
recog_mom = polygon_layer(99, 39, "recog_mom")
recog_momf = polygon_layer(99, 40, "recog_momf")
recog_pcm = polygon_layer(99, 100, "recog_pcm")

colopen_drw = polygon_layer(101, 0, "colopen_drw")

graphmetal1_drw = polygon_layer(109, 0, "graphmetal1_drw")
graphmetal1_filler = polygon_layer(109, 22, "graphmetal1_filler")
graphmetal1_nofill = polygon_layer(109, 23, "graphmetal1_nofill")
graphmetal1_slit = polygon_layer(109, 24, "graphmetal1_slit")
graphmetal1_opc = polygon_layer(109, 26, "graphmetal1_opc")

graphmet1l_drw = polygon_layer(110, 0, "graphmet1l_drw")
graphmet1l_filler = polygon_layer(110, 22, "graphmet1l_filler")
graphmet1l_nofill = polygon_layer(110, 23, "graphmet1l_nofill")
graphmet1l_slit = polygon_layer(110, 24, "graphmet1l_slit")
graphmet1l_opc = polygon_layer(110, 26, "graphmet1l_opc")

extblock_drw = polygon_layer(111, 0, "extblock_drw")

nldd_drw = polygon_layer(112, 0, "nldd_drw")

pldd_drw = polygon_layer(113, 0, "pldd_drw")

next_drw = polygon_layer(114, 0, "next_drw")

pext_drw = polygon_layer(115, 0, "pext_drw")

nexthv_drw = polygon_layer(116, 0, "nexthv_drw")

pexthv_drw = polygon_layer(117, 0, "pexthv_drw")

graphgate_drw = polygon_layer(118, 0, "graphgate_drw")

sinwg_drw = polygon_layer(119, 0, "sinwg_drw")
sinwg_filler = polygon_layer(119, 22, "sinwg_filler")
sinwg_nofill = polygon_layer(119, 23, "sinwg_nofill")

mempad_drw = polygon_layer(124, 0, "mempad_drw")

topvia1_drw = polygon_layer(125, 0, "topvia1_drw")

topmetal1_drw = polygon_layer(126, 0, "topmetal1_drw")
topmetal1_pin = polygon_layer(126, 2, "topmetal1_pin")
topmetal1_mask = polygon_layer(126, 20, "topmetal1_mask")
topmetal1_filler = polygon_layer(126, 22, "topmetal1_filler")
topmetal1_nofill = polygon_layer(126, 23, "topmetal1_nofill")
topmetal1_slit = polygon_layer(126, 24, "topmetal1_slit")
topmetal1_text = label_layer(126, 25, "topmetal1_text")
topmetal1_noqrc = polygon_layer(126, 28, "topmetal1_noqrc")
topmetal1_res = polygon_layer(126, 29, "topmetal1_res")
topmetal1_iprobe = polygon_layer(126, 33, "topmetal1_iprobe")
topmetal1_diffprb = polygon_layer(126, 34, "topmetal1_diffprb")

inldpwl_drw = polygon_layer(127, 0, "inldpwl_drw")

polyres_drw = polygon_layer(128, 0, "polyres_drw")
polyres_pin = polygon_layer(128, 2, "polyres_pin")

vmim_drw = polygon_layer(129, 0, "vmim_drw")

nbulaycut_drw = polygon_layer(131, 0, "nbulaycut_drw")

antmetal1_drw = polygon_layer(132, 0, "antmetal1_drw")

topvia2_drw = polygon_layer(133, 0, "topvia2_drw")

topmetal2_drw = polygon_layer(134, 0, "topmetal2_drw")
topmetal2_pin = polygon_layer(134, 2, "topmetal2_pin")
topmetal2_mask = polygon_layer(134, 20, "topmetal2_mask")
topmetal2_filler = polygon_layer(134, 22, "topmetal2_filler")
topmetal2_nofill = polygon_layer(134, 23, "topmetal2_nofill")
topmetal2_slit = polygon_layer(134, 24, "topmetal2_slit")
topmetal2_text = label_layer(134, 25, "topmetal2_text")
topmetal2_noqrc = polygon_layer(134, 28, "topmetal2_noqrc")
topmetal2_res = polygon_layer(134, 29, "topmetal2_res")
topmetal2_iprobe = polygon_layer(134, 33, "topmetal2_iprobe")
topmetal2_diffprb = polygon_layer(134, 34, "topmetal2_diffprb")

snsring_drw = polygon_layer(135, 0, "snsring_drw")

sensor_drw = polygon_layer(136, 0, "sensor_drw")

snsarms_drw = polygon_layer(137, 0, "snsarms_drw")

snscmosvia_drw = polygon_layer(138, 0, "snscmosvia_drw")

colwind_drw = polygon_layer(139, 0, "colwind_drw")

flm_drw = polygon_layer(142, 0, "flm_drw")

hafniumox_drw = polygon_layer(143, 0, "hafniumox_drw")

memvia_drw = polygon_layer(145, 0, "memvia_drw")

thinfilmres_drw = polygon_layer(146, 0, "thinfilmres_drw")

rfmem_drw = polygon_layer(147, 0, "rfmem_drw")

norcx_drw = polygon_layer(148, 0, "norcx_drw")
norcx_m2m3 = polygon_layer(148, 41, "norcx_m2m3")
norcx_m2m4 = polygon_layer(148, 42, "norcx_m2m4")
norcx_m2m5 = polygon_layer(148, 43, "norcx_m2m5")
norcx_m2tm1 = polygon_layer(148, 44, "norcx_m2tm1")
norcx_m2tm2 = polygon_layer(148, 45, "norcx_m2tm2")
norcx_m3m4 = polygon_layer(148, 46, "norcx_m3m4")
norcx_m3m5 = polygon_layer(148, 47, "norcx_m3m5")
norcx_m3tm1 = polygon_layer(148, 48, "norcx_m3tm1")
norcx_m3tm2 = polygon_layer(148, 49, "norcx_m3tm2")
norcx_m4m5 = polygon_layer(148, 50, "norcx_m4m5")
norcx_m4tm1 = polygon_layer(148, 51, "norcx_m4tm1")
norcx_m4tm2 = polygon_layer(148, 52, "norcx_m4tm2")
norcx_m5tm1 = polygon_layer(148, 53, "norcx_m5tm1")
norcx_m5tm2 = polygon_layer(148, 54, "norcx_m5tm2")
norcx_tm1tm2 = polygon_layer(148, 55, "norcx_tm1tm2")
norcx_m1sub = polygon_layer(148, 123, "norcx_m1sub")
norcx_m2sub = polygon_layer(148, 124, "norcx_m2sub")
norcx_m3sub = polygon_layer(148, 125, "norcx_m3sub")
norcx_m4sub = polygon_layer(148, 126, "norcx_m4sub")
norcx_m5sub = polygon_layer(148, 127, "norcx_m5sub")
norcx_tm1sub = polygon_layer(148, 300, "norcx_tm1sub")
norcx_tm2sub = polygon_layer(148, 301, "norcx_tm2sub")

snsbotvia_drw = polygon_layer(149, 0, "snsbotvia_drw")

snstopvia_drw = polygon_layer(151, 0, "snstopvia_drw")

deepvia_drw = polygon_layer(152, 0, "deepvia_drw")

fgetch_drw = polygon_layer(153, 0, "fgetch_drw")

ctrgat_drw = polygon_layer(154, 0, "ctrgat_drw")

fgimp_drw = polygon_layer(155, 0, "fgimp_drw")

emwihv_drw = polygon_layer(156, 0, "emwihv_drw")

lbe_drw = polygon_layer(157, 0, "lbe_drw")

alcustop_drw = polygon_layer(159, 0, "alcustop_drw")

nometfiller_drw = polygon_layer(160, 0, "nometfiller_drw")

prboundary_drw = polygon_layer(189, 0, "prboundary_drw")

exchange0_drw = polygon_layer(190, 0, "exchange0_drw")
exchange0_pin = polygon_layer(190, 2, "exchange0_pin")
exchange0_text = label_layer(190, 25, "exchange0_text")

exchange1_drw = polygon_layer(191, 0, "exchange1_drw")
exchange1_pin = polygon_layer(191, 2, "exchange1_pin")
exchange1_text = label_layer(191, 25, "exchange1_text")

exchange2_drw = polygon_layer(192, 0, "exchange2_drw")
exchange2_pin = polygon_layer(192, 2, "exchange2_pin")
exchange2_text = label_layer(192, 25, "exchange2_text")

exchange3_drw = polygon_layer(193, 0, "exchange3_drw")
exchange3_pin = polygon_layer(193, 2, "exchange3_pin")
exchange3_text = label_layer(193, 25, "exchange3_text")

exchange4_drw = polygon_layer(194, 0, "exchange4_drw")
exchange4_pin = polygon_layer(194, 2, "exchange4_pin")
exchange4_text = label_layer(194, 25, "exchange4_text")

isonwell_drw = polygon_layer(257, 0, "isonwell_drw")

for _layer_name in _LAYER_DEFS:
    globals().pop(_layer_name, None)

logger.info(
    "Layer definitions registered; polygon counts will be logged as layers are loaded."
)
