"""Business presentation of the current project catalog, also used by the desktop reader."""

PROJECT_CARDS = (
    ("mmu", "MMU", ()),
    ("hurjet", "Hürjet", (("hrj", "HRJ"), ("hsp", "HSP"), ("navy", "Navy"))),
    ("hurkus", "Hürkuş-2", (("hurkus_2_tc", "TC"), ("hyeu", "HYEU"))),
    ("gokbey_sivil", "Gökbey Sivil", (
        ("gokbey_sivil", "TC"), ("gokbey_sivil_mc_hems", "MC HEMS"),
    )),
    ("gokbey_jandarma", "Gökbey Jandarma", (
        ("gokbey_jandarma", "TC"), ("gokbey_jandarma_mc_tei", "MC TEI"),
    )),
    ("ogm_sah_10_ton_gmh", "OGM SAH / 10 TON GMH", ()),
    ("ozgur", "Özgür", (
        ("blok30", "Blok 30"), ("blok4050", "Blok 40/50"), ("hys", "HYS"), ("aesa", "AESA"),
    )),
    ("havasoj", "Havasoj", (("havasoj_stc1", "STC1"), ("havasoj_stc2", "STC2"))),
    ("bkm", "BKM", ()),
)


def _selection_entries():
    order = 0
    for key, title, members in PROJECT_CARDS:
        group = {"key": key, "label": title} if members else None
        for slug, label in members or ((key, title),):
            yield slug, {"order": order, "label": label, "group": group}
            order += 1


PROJECT_SELECTION = dict(_selection_entries())

# Pre-migration copies can contain the original project names.
LEGACY_PROJECT_NAMES = {
    ("gokbey_jandarma", "Gökbey Jandarma"): "Gökbey Jandarma TC",
    ("gokbey_sivil", "Gökbey Sivil"): "Gökbey Sivil TC",
    ("hrj", "HJT"): "HRJ",
}
