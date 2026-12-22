# AI 評價用的知識

一般規則；流派部分由設定功能寫入。

## Build（尚未設定）
- 「設定」會詢問你的攻略，並把流派規則寫在這裡。

## 遊戲機制（已在遊戲中驗證）
- **抗性懲罰**取決於你**目前所在**的章節：章節 1：0，章節 2：−10，章節 3：−20（兩者都已確認）。之後為推測：每章節 −10，終局 −60。上限是 75%。混沌目前沒有懲罰。
- **1 力量 = +2 生命**（已確認）。每次升級約 +12 生命。
- **能力值不足：**如果卸下的物品提供力量、敏捷或智慧，其他已裝備的物品可能會無法使用。程式會計算並提出警告。
- 每個 Charm 都需要一個 Charm 欄位，最多 6 個：腰帶給 1–2 個，Medallion 任務（第 2 章）、Notable Hunter's Talisman（天賦樹或護身符上）、使用中武器的 Rune of Liberation 和身體護甲的 Idol of Maxarius 各 +1。程式會自動計算。

## 製作規則 1.0
- **Transmutation**：白裝 → 魔法（1 條詞綴）。**Augmentation**：為魔法物品新增一條詞綴。如果缺少前綴或後綴，**必定**會補上缺少的那一種。魔法：最多 1 條前綴 + 1 條後綴。
- **Regal**：魔法 → 稀有（+1 條隨機詞綴）。**Exalted**：稀有 +1 條詞綴。如果前綴全滿，**必定**是後綴（反之亦然）。稀有：最多 3 + 3。
- **Alchemy**：白裝／魔法 → 有 4 條詞綴的稀有，原有詞綴會消失。只用在物品等級高的基底上，否則只會得到低階詞綴。
- **Chaos Orb**：移除一條隨機詞綴，再新增一條。Exalted 和 Chaos 是**交易用的通貨**，劇情期間請省著用。
- **Divine、Annulment、Fracturing、Vaal** 留到終局。Vaal 會汙染物品，有風險。
- **精髓**（Lesser／一般／Greater）：把魔法物品變成稀有，並新增一條固定的詞綴。如果物品已經有同一群組的詞綴，就**不能**使用。Perfect 精髓只能用在稀有物品。例如：Insulation = 火焰抗性，Thawing = 冰冷，Grounding = 閃電，Body = 生命，Enhancement = 防禦 %，Sorcery = Spell Damage（長杖 38–43% more）。
- **Artificer's Orb**：為武器／長杖／防具加上插槽（雙手武器和胸甲各 2 個，頭盔／手套／鞋子各 1 個）。**符文**無法取出，只能覆蓋。
  - Lesser Desert／Glacial／Storm：防具 +10% 火焰／冰冷／閃電（沒有「Lesser」的 Storm：+14%）。
  - Lesser Body：防具 +30 生命。
  - Lesser／一般 Iron：長杖 +25／+40% Spell Damage。
- **城堡材料**（1.0.0c 起：Sanguar Resin = 武器，Sanguar Thread = 防具／腰帶，Sanguar Oil = 戒指／項鍊；之前是 Crimson Copper／Leather／Silver）：在 Reforging Bench 提升你指定的一條詞綴的階級。物品等級最高只到 **35**。之後物品會變成 **fractured**，而且**每件物品只能用一個城堡材料**。
- **Gnawed Jawbone／Rib／Collarbone**（武器／防具／飾品與腰帶）：對物品等級 64 以下的稀有物品進行 Desecration。在 **Well of Souls** 從 **3 條中選 1 條**詞綴。需要有空位，否則會取代一條隨機詞綴。一件物品只能有一條 desecrated 詞綴。
- 品質：Whetstone 只用在攻擊武器上。Armourer's Scrap 留到終局。有**插槽或品質**的物品請**分解**而不要賣掉，這樣能得到 Shard。
- 你升級時，商人會更換商品。攻略中給商人用的正規表示式放在搜尋字串裡。

## 改版
- 1.0.0 之後的變動寫在 patch-status.md（程式每次提問都會附上這個檔案）。

## 玩家的偏好
- 想要簡短清楚的判定。有時會做出和建議不同的決定，這沒有關係。
- 白裝和不適合流派的物品只要簡單帶過。
