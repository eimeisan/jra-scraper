DATE = sys.argv[1] if len(sys.argv) > 1 else datetime.today().strftime("%Y%m%d")
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
SLEEP = 1.5
SAVE_DIR = Path.home() / "Documents" / "Premiere"
SAVE_DIR.mkdir(parents=True, exist_ok=True)

def fetch_text(url):
    r = requests.get(url, headers=HEADERS, timeout=15)
    r.encoding = "euc-jp"
    return r.text

def get_race_ids(date):
    soup = BeautifulSoup(fetch_text(
        f"https://race.netkeiba.com/top/race_list_sub.html?kaisai_date={date}"), "html.parser")
    seen, ids = set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "race_id=" in href:
            rid = href.split("race_id=")[1].split("&")[0].strip()
            if len(rid) == 12 and rid.isdigit() and rid not in seen:
                seen.add(rid); ids.append(rid)
    return sorted(ids)

def clean_col(c):
    """列名からスペース・記号を除去して正規化"""
    return "".join(str(c).split())

def get_shutuba(race_id):
    url = f"https://race.netkeiba.com/race/shutuba.html?race_id={race_id}"
    text = fetch_text(url)
    try:
        tables = pd.read_html(io.StringIO(text))
        for t in tables:
            # MultiIndexをフラット化（スペース除去しながら）
            if isinstance(t.columns, pd.MultiIndex):
                new_cols = []
                for col in t.columns:
                    parts = [clean_col(s) for s in col if "Unnamed" not in str(s) and clean_col(s)]
                    # 重複する部分は1つに（('枠','枠') → '枠'）
                    seen_p = []
                    for p in parts:
                        if p not in seen_p:
                            seen_p.append(p)
                    new_cols.append("_".join(seen_p))
                t.columns = new_cols
            else:
                t.columns = [clean_col(c) for c in t.columns]

            # 馬番か馬名がある表を対象とする
            if not any("馬番" in c or "馬名" in c for c in t.columns):
                continue

            t = t.dropna(how="all")

            # 不要列を削除
            drop_cols = [c for c in t.columns if any(x in c for x in
                         ["Unnamed","お気に入り","メモ","グループ","登録"])]
            t = t.drop(columns=drop_cols, errors="ignore")

            # 列名を統一
            rename = {}
            for c in t.columns:
                cc = c.replace("_","")
                if cc == "枠":           rename[c] = "枠"
                elif "馬番" in cc:       rename[c] = "馬番"
                elif "印" == cc:         rename[c] = "印"
                elif "馬名" in cc:       rename[c] = "馬名"
                elif "性齢" in cc:       rename[c] = "性齢"
                elif "斤量" in cc:       rename[c] = "斤量"
                elif "騎手" in cc:       rename[c] = "騎手"
                elif "厩舎" in cc:       rename[c] = "厩舎"
                elif "馬体重" in cc:     rename[c] = "馬体重"
                elif "人気" in cc:       rename[c] = "人気"
            t = t.rename(columns=rename)

            # 印・人気は不要なので削除
            t = t.drop(columns=["印","人気"], errors="ignore")
            t["race_id"] = race_id
            return t

    except Exception as e:
        print(f"(失敗:{e})", end="")
    return pd.DataFrame()

def get_odds(race_id):
    """JSONのAPIから単勝・複勝オッズ → {馬番文字列: (単勝, 複勝)}"""
    url = f"https://race.netkeiba.com/api/api_get_jra_odds.html?race_id={race_id}&type=1"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        js = r.json()
        data = js.get("data", {})
        odds_block = data.get("odds", {})
        # odds_blockが辞書でない場合（"none"などの文字列）はスキップ
        if not isinstance(odds_block, dict):
            return {}
        tansho  = odds_block.get("1", {})
        fukusho = odds_block.get("2", {})
        if not isinstance(tansho, dict):
            return {}
        result = {}
        for ban, vals in tansho.items():
            ban_int = str(int(float(ban)))
            tan = vals[0] if isinstance(vals, list) and vals else "-"
            fuku = fukusho.get(ban, ["-","-"])
            fuku_str = f"{fuku[0]}〜{fuku[1]}" if isinstance(fuku, list) and len(fuku) >= 2 else "-"
            result[ban_int] = (tan, fuku_str)
        return result
    except Exception as e:
        return {}

def label(rid):
    m = {"01":"札幌","02":"函館","03":"福島","04":"新潟","05":"東京",
         "06":"中山","07":"中京","08":"京都","09":"阪神","10":"小倉"}
    return f"{rid[:4]}/{m.get(rid[4:6],rid[4:6])}{int(rid[6:8])}回{int(rid[8:10])}日/{int(rid[10:12])}R"

print(f"=== {DATE} 全レース取得 ===")
ids = get_race_ids(DATE)
print(f"{len(ids)}レース検出")
if not ids:
    print("⚠️  レースが見つかりません")
    sys.exit()

all_frames = []
for i, rid in enumerate(ids, 1):
    print(f"[{i:02d}/{len(ids)}] {label(rid)}", end=" ... ", flush=True)
    df = get_shutuba(rid); time.sleep(SLEEP)
    od = get_odds(rid);    time.sleep(SLEEP)

    if not df.empty:
        df["レース"] = label(rid)
        if "馬番" in df.columns and od:
            ban_series = df["馬番"].astype(str).str.replace(r"\.0$","",regex=True)
            df["単勝オッズ"] = ban_series.map(lambda x: od.get(x,("-","-"))[0])
            df["複勝オッズ"] = ban_series.map(lambda x: od.get(x,("-","-"))[1])
        else:
            df["単勝オッズ"] = "-"
            df["複勝オッズ"] = "-"

        cols = ["レース","race_id","枠","馬番","馬名","性齢","斤量","騎手","厩舎","馬体重","単勝オッズ","複勝オッズ"]
        df = df[[c for c in cols if c in df.columns]]
        all_frames.append(df)
        has_odds = any(v != "-" for v in df["単勝オッズ"]) if "単勝オッズ" in df.columns else False
        print(f"✓ {len(df)}頭 [{'オッズ✓' if has_odds else 'オッズ-'}]")
    else:
        print("- データなし")

if all_frames:
    result = pd.concat(all_frames, ignore_index=True)
    out = SAVE_DIR / f"{DATE}_jra.csv"
    result.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n✅ 保存完了: {out} ({len(result)}行)")
    print(f"列: {list(result.columns)}")
