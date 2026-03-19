"""
consolidator.py — Merge all readers into a single unified DataFrame.

Pipeline:
1. consolidate_all()  →  long-format DataFrame (name, group, skill_code, era,
                          total_score, level, interpretation)
2. pivot_to_wide()    →  one row per student, SK01-SK12 as columns

Design notes
------------
* normalize_name()  strips accents via NFKD so 'Diaz' and 'Diaz' (with or
  without tildes) resolve to the same key across eras.
* pivot_to_wide() uses (normalized_name, skill_code) — NOT including group —
  as the per-skill dedup key.  This is intentional: readers may produce
  slightly different group codes for the same student (e.g. 'IA31' vs 'IA 31'
  from different Excel layouts).  Keying on name+skill guarantees that a
  skill present in only one era is always preserved in the final row.
* The canonical group is taken from the student's newest-era record so the
  wide DataFrame always has one authoritative group value per student.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from typing import Callable, Optional

import pandas as pd

import config as _config
from config import SK_CODES
from models.student_record import StudentRecord
from services.readers.reader_factory import get_reader_and_path

logger = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[int, int, str], None]]


# ---------------------------------------------------------------------------
# Name normalization
# ---------------------------------------------------------------------------

def normalize_name(name: str) -> str:
    """Normalize a student name for cross-era deduplication.

    Steps: strip -> NFKD decomposition (drops combining accents) -> lowercase.
    'Villicana Aranda Miguel Angel' and the accented variant both become
    'villicana aranda miguel angel'.
    """
    if not isinstance(name, str) or not name:
        return ""
    name = name.strip()
    nfkd = unicodedata.normalize("NFKD", name)
    result = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    if result in ("nan", "none"):
        return ""
    # Collapse internal whitespace so "BERNAL  DIAZ" == "BERNAL DIAZ"
    return " ".join(result.split())


def normalize_matricula(mat: object) -> str:
    """Normalize a matrícula/No.Control for cross-source identity matching.

    Strips whitespace, uppercases, removes all non-alphanumeric characters
    so that 'IA-2024-0001', 'IA 2024 0001', and 'IA20240001' all resolve
    to the same key 'IA20240001'.  Returns '' for None, nan, or junk values.
    """
    if mat is None:
        return ""
    s = str(mat).strip()
    if s.lower() in ("nan", "none", "", "0"):
        return ""
    result = "".join(c.upper() for c in s if c.isalnum())
    return "" if result in ("0", "NAN", "NONE") else result


def _normalize_group(group: str) -> str:
    """Normalize a group code: strip, uppercase, collapse internal whitespace."""
    if not isinstance(group, str):
        return ""
    return group.strip().upper().replace(" ", "")


# Regex for UPA matrícula values: "UP" followed by 4+ digits (e.g. "UP240687").
# These sometimes land in the group column due to reader column mis-detection.
_MATRICULA_RE = re.compile(r"^UP\d{4,}$", re.IGNORECASE)


def _is_matricula_like(val: str) -> bool:
    """Return True if *val* looks like a UPA matrícula (e.g. 'UP240687')."""
    return bool(_MATRICULA_RE.match(val))


# ---------------------------------------------------------------------------
# Cross-field matrícula recovery
# ---------------------------------------------------------------------------

def _recover_matriculas(df: pd.DataFrame) -> pd.DataFrame:
    """Move matrícula values trapped in the group column to the matricula column.

    Some Excel layouts cause readers to put the matrícula (e.g. 'UP240687')
    into StudentRecord.group.  This function detects that pattern and moves
    the value to the correct field before identity resolution runs.
    """
    mat_mask = df["group"].apply(_is_matricula_like)
    if not mat_mask.any():
        return df

    df = df.copy()
    # Only recover into matricula when it's currently empty
    empty_mat = df["matricula"].apply(
        lambda m: not m or str(m).strip().lower() in ("", "nan", "none")
    )
    recovery_mask = mat_mask & empty_mat
    df.loc[recovery_mask, "matricula"] = df.loc[recovery_mask, "group"]
    # Clear the fake group values regardless (even if matricula was already set)
    df.loc[mat_mask, "group"] = ""
    logger.info(
        "Matricula recovery: moved %d UP-style IDs from group -> matricula "
        "(%d were new, %d already had matricula)",
        mat_mask.sum(), recovery_mask.sum(), mat_mask.sum() - recovery_mask.sum(),
    )
    return df


# ---------------------------------------------------------------------------
# Identity resolution
# ---------------------------------------------------------------------------

def _build_identity_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Assign a canonical identity_key to every record.

    Resolution cascade (per record):
    1. Own normalized matrícula — if the reader extracted one.
    2. Exact fingerprint match — frozenset of name words matches a known
       (matrícula, name) pair from another source.
    3. Subset / superset word match — the record's name words are a
       subset of (or superset of) a known ID's word set.  Constrained by
       group when ambiguous so 'VERGARA' in group AER00A only matches
       the one Vergara in that group, not every Vergara in the dataset.
    4. Normalized name — last resort.

    Ambiguous fingerprints (same word-set, two distinct IDs) are left
    unresolved so each record retains its own normalized name as the key.
    """
    df = df.copy()

    if "matricula" not in df.columns:
        df["matricula"] = ""

    df["_norm_mat"] = df["matricula"].apply(normalize_matricula)

    # Fingerprint: frozenset of words — handles word-order variations
    df["_name_fp"] = df["normalized_name"].apply(
        lambda n: frozenset(n.split()) if isinstance(n, str) and len(n.split()) >= 2 else None
    )

    # ------ Build lookup indices from ID-bearing records ------

    # fingerprint → matrícula  (exact word-set match)
    fp_to_mat: dict[frozenset, str | None] = {}
    for _, row in df[df["_norm_mat"] != ""].iterrows():
        fp = row["_name_fp"]
        if fp is None:
            continue
        mat = row["_norm_mat"]
        if fp in fp_to_mat:
            if fp_to_mat[fp] != mat:
                fp_to_mat[fp] = None          # ambiguous
        else:
            fp_to_mat[fp] = mat

    # matrícula → all name words ever seen for that ID
    mat_to_words: dict[str, set[str]] = {}
    for _, row in df[df["_norm_mat"] != ""].iterrows():
        mat = row["_norm_mat"]
        nn = row["normalized_name"]
        if isinstance(nn, str) and nn:
            mat_to_words.setdefault(mat, set()).update(nn.split())

    # word → set of matrícula candidates
    word_to_mats: dict[str, set[str]] = {}
    for mat, words in mat_to_words.items():
        for w in words:
            word_to_mats.setdefault(w, set()).add(mat)

    # matrícula → set of groups seen (for group-constrained disambiguation)
    mat_to_groups: dict[str, set[str]] = {}
    for _, row in df[df["_norm_mat"] != ""].iterrows():
        mat = row["_norm_mat"]
        g = row.get("group", "")
        if g:
            mat_to_groups.setdefault(mat, set()).add(g)

    def _resolve(row):
        # Priority 1: own matrícula
        if row["_norm_mat"]:
            return row["_norm_mat"]

        # Priority 2: exact fingerprint match
        fp = row["_name_fp"]
        if fp is not None:
            matched = fp_to_mat.get(fp)
            if matched:                       # None = ambiguous → skip
                return matched

        # Priority 3: word-set subset/superset matching
        # Find all matrícula candidates whose word set CONTAINS every
        # word in this record's name (subset match handles both
        # single-word "VERGARA" and partial "VERGARA RODRIGUEZ").
        nn = row["normalized_name"]
        if isinstance(nn, str) and nn:
            words = set(nn.split())
            # Intersect candidate sets: matrícula must contain ALL words
            candidates: set[str] | None = None
            for w in words:
                w_mats = word_to_mats.get(w, set())
                candidates = set(w_mats) if candidates is None else candidates & w_mats
            if not candidates:
                candidates = set()

            # Disambiguate by group when multiple candidates remain
            if len(candidates) > 1:
                row_group = row.get("group", "")
                if row_group:
                    group_filtered = {
                        m for m in candidates
                        if row_group in mat_to_groups.get(m, set())
                    }
                    if group_filtered:
                        candidates = group_filtered

            if len(candidates) == 1:
                return next(iter(candidates))

        # Fallback: normalized name
        return nn or "unknown"

    df["identity_key"] = df.apply(_resolve, axis=1)
    df.drop(columns=["_norm_mat", "_name_fp"], inplace=True)
    return df


# ---------------------------------------------------------------------------
# Aggregation helpers for metadata selection
# ---------------------------------------------------------------------------

def _longest_str(series: pd.Series) -> str:
    """Return the longest non-empty string from *series*.

    Used to pick the most complete student name across all records
    (e.g. 'RUBEN SALVADOR NEGRETE CARREON' over 'RUBEN').
    """
    valid = series.dropna().astype(str)
    valid = valid[valid.str.len() > 0]
    if valid.empty:
        return ""
    return valid.iloc[valid.str.len().values.argmax()]


def _best_group(series: pd.Series) -> str:
    """Return the most likely *group code* from *series*.

    Rejects values that look like matrícula (e.g. 'UP240687') since those
    sometimes leak into the group column.  Among the remaining candidates
    prefers short values (real group codes like 'AER00A' are ≤10 chars).
    """
    valid = series.dropna().astype(str)
    valid = valid[valid.str.len() > 0]
    if valid.empty:
        return ""
    # Reject matrícula-like values
    valid = valid[~valid.apply(_is_matricula_like)]
    if valid.empty:
        return ""
    short = valid[valid.str.len() <= 10]
    target = short if not short.empty else valid
    modes = target.mode()
    return modes.iloc[0] if not modes.empty else target.iloc[0]


# ---------------------------------------------------------------------------
# Wide-format pivot  (Full Cumulative Join)
# ---------------------------------------------------------------------------

def pivot_to_wide(long_df: pd.DataFrame) -> pd.DataFrame:
    """Convert long-format scored DataFrame to wide format.

    Every student becomes a SINGLE row.  The merge strategy is a
    *full cumulative join*:
    - For each (student, skill) pair, the NEWEST era's record wins.
    - If a skill exists only in an older era, it is preserved — no data loss.
    - Students whose group code differs across readers/eras are still merged
      correctly because group is NOT part of the per-skill dedup key.

    Args:
        long_df: Long-format DataFrame with columns:
                 name, group, skill_code, era,
                 total_score, level, interpretation.

    Returns:
        Wide-format DataFrame:
          display_name, normalized_name, group, eras,
          SK01..SK12,
          SK01_level..SK12_level,
          SK01_interpretation..SK12_interpretation.
    """
    if long_df is None or long_df.empty:
        return long_df

    df = long_df.copy()
    df["normalized_name"] = df["name"].apply(normalize_name)
    df["group"] = df["group"].apply(_normalize_group)

    # Recover matrícula values trapped in the group column (e.g. "UP240687")
    # MUST run before identity resolution so the recovered IDs participate.
    df = _recover_matriculas(df)

    # Resolve cross-reader identity: assign a canonical key per student.
    # Records with a matrícula use it as the key; others are matched by
    # name-fingerprint to a known ID, or fall back to normalized_name.
    df = _build_identity_keys(df)

    # ---- DEBUG EXPORT (temporary — remove once fragmentation is resolved) ----
    try:
        _debug_cols = [
            "name", "normalized_name", "matricula", "identity_key",
            "group", "skill_code", "era",
        ]
        _debug_df = df[[c for c in _debug_cols if c in df.columns]].copy()
        _debug_path = _config.ROOT_DATA_DIR / "debug_identities.csv"
        _debug_df.sort_values(["identity_key", "skill_code", "era"]).to_csv(
            _debug_path, index=False, encoding="utf-8-sig"
        )
        logger.info("DEBUG: identity audit saved to %s (%d rows)", _debug_path, len(_debug_df))
    except Exception as _e:
        logger.warning("DEBUG export failed: %s", _e)
    # ---- END DEBUG EXPORT ----

    # Sort so that the newest era comes first; groupby(...).first() picks it.
    df = df.sort_values("era", ascending=False)

    # -----------------------------------------------------------------------
    # Per-skill dedup: (identity_key, skill_code) → one record (newest era).
    # Keying on identity_key instead of normalized_name means a student whose
    # name is formatted differently across files still gets one row.
    # -----------------------------------------------------------------------
    deduped = df.groupby(
        ["identity_key", "skill_code"],
        as_index=False,
        sort=False,
    ).first()

    # Canonical metadata per student.
    # - display_name: LONGEST name string (most complete) across all records
    # - group: most frequent short value (real group codes ≤ 10 chars)
    # This avoids truncated names from rubric files and matrícula in group.
    meta = df.groupby("identity_key", sort=False).agg(
        display_name=("name", _longest_str),
        normalized_name=("normalized_name", _longest_str),
        group=("group", _best_group),
    ).reset_index()

    # Eras that contributed data for each student
    eras_df = (
        deduped.groupby("identity_key")["era"]
        .apply(lambda x: " / ".join(sorted(x.dropna().unique())))
        .reset_index()
        .rename(columns={"era": "eras"})
    )

    def _pivot(value_col: str, suffix: str) -> pd.DataFrame:
        pivoted = deduped.pivot_table(
            index="identity_key",
            columns="skill_code",
            values=value_col,
            aggfunc="first",
        ).reset_index()
        pivoted.columns.name = None
        if suffix:
            pivoted = pivoted.rename(columns={
                sk: f"{sk}{suffix}" for sk in SK_CODES if sk in pivoted.columns
            })
        return pivoted

    scores_wide = _pivot("total_score", "")
    levels_wide = _pivot("level", "_level")
    interps_wide = _pivot("interpretation", "_interpretation")

    wide = scores_wide
    wide = wide.merge(levels_wide, on="identity_key", how="left")
    wide = wide.merge(interps_wide, on="identity_key", how="left")
    wide = wide.merge(meta, on="identity_key", how="left")
    wide = wide.merge(eras_df, on="identity_key", how="left")

    # Ordered columns: identity → scores → levels → interpretations
    identity = ["display_name", "normalized_name", "identity_key", "group", "eras"]
    sk_scores = [sk for sk in SK_CODES if sk in wide.columns]
    sk_levels = [f"{sk}_level" for sk in SK_CODES if f"{sk}_level" in wide.columns]
    sk_interps = [f"{sk}_interpretation" for sk in SK_CODES if f"{sk}_interpretation" in wide.columns]
    col_order = [c for c in identity + sk_scores + sk_levels + sk_interps if c in wide.columns]
    wide = wide[col_order]

    logger.info(
        "Pivoted to wide format: %d unique students, %d skill score columns",
        len(wide),
        len(sk_scores),
    )
    return wide


# ---------------------------------------------------------------------------
# Main consolidation entry point
# ---------------------------------------------------------------------------

def consolidate_all(
    eras: list[str] | None = None,
    progress_callback: ProgressCallback = None,
) -> pd.DataFrame:
    """Consolidate all SK data across eras into a single long-format DataFrame.

    The factory may return multiple (reader, path) pairs per (skill, era) —
    e.g. SK10 has both a forms folder and several activity rubric folders in
    2024-3.  Each pair is processed independently; the processed_folders set
    prevents the same physical folder from being read twice (relevant when
    SK07/SK08/SK09 all map to the same combined rubric directory).

    Args:
        eras: List of eras to process. Defaults to ['2024-3', '2025-3'].
        progress_callback: Optional (current_step, total_steps, message).

    Returns:
        Long-format DataFrame with columns:
          email, group, name, skill_code, era, evaluator,
          total_score, level, interpretation.
    """
    if eras is None:
        eras = ["2024-3", "2025-3"]

    all_records: list[StudentRecord] = []
    total_steps = len(SK_CODES) * len(eras)
    current_step = 0

    # Tracks folder paths already read to avoid re-processing shared folders
    # (SK07/SK08/SK09 share a combined rubric folder; SK11/SK12 share the
    # Creatividad e Innovacion workbook).
    processed_folders: set[str] = set()

    for era in eras:
        for sk_code in SK_CODES:
            current_step += 1
            msg = f"Procesando {sk_code} ({era})..."

            if progress_callback:
                progress_callback(current_step, total_steps, msg)

            pairs = get_reader_and_path(sk_code, era)
            if not pairs:
                logger.debug("Skipping %s/%s - no reader/path", sk_code, era)
                continue

            for reader, folder_path in pairs:
                folder_key = f"{era}::{folder_path}"
                if folder_key in processed_folders:
                    logger.debug(
                        "Skipping %s/%s - folder already processed: %s",
                        sk_code, era, folder_path.name,
                    )
                    continue
                processed_folders.add(folder_key)

                try:
                    records = reader.read(folder_path, sk_code)
                    all_records.extend(records)
                    logger.info(
                        "Consolidated %s/%s: %d records from '%s'",
                        sk_code, era, len(records), folder_path.name,
                    )
                except OSError as e:
                    logger.error(
                        "OS error reading %s/%s from %s: %s",
                        sk_code, era, folder_path, e,
                    )
                except Exception as e:
                    logger.error(
                        "Unexpected error reading %s/%s from %s: %s",
                        sk_code, era, folder_path, e,
                        exc_info=True,
                    )

    if not all_records:
        logger.warning("No records consolidated!")
        return pd.DataFrame()

    df = pd.DataFrame([
        {
            "email":          r.email,
            "matricula":      r.matricula,
            "group":          r.group,
            "name":           r.name,
            "skill_code":     r.skill_code,
            "era":            r.era,
            "evaluator":      r.evaluator,
            "total_score":    r.total_score,
            "level":          r.level,
            "interpretation": r.interpretation,
        }
        for r in all_records
    ])

    logger.info(
        "Consolidation complete: %d records, %d unique students, %d skills",
        len(df),
        df["name"].nunique(),
        df["skill_code"].nunique(),
    )

    if progress_callback:
        progress_callback(total_steps, total_steps, "Consolidacion completa!")

    return df
