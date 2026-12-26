# 見る・編集する

[保存](saving.md) するまで，編集は印を付けるだけです．印は終了しても覚えていて，同じ dataset を開くとまた表示します．ただし，その間に dataset が変わったり，場所が移ったりした場合は表示しません．

## episode の中を移動する

| キー | 動作 |
|---|---|
| ++space++ | 再生 / 一時停止 |
| ++comma++ ++period++ または ++left++ ++right++ | 1 frame 戻る / 進む |
| ++shift+left++ ++shift+right++ または ++less-than++ ++greater-than++ | 10 frame 戻る / 進む |
| ++home++ ++end++ | 残す範囲の最初 / 最後の frame |
| ++up++ ++down++ または ++k++ ++j++ | 前 / 次の episode |

mouse では，curve の上かバーの上の段を drag すると，映像がついてきます．drag の途中で pointer がバーから外れてもかまいません．curve かバーの上で wheel を回すと，1 frame ずつ動きます．一覧の episode を click すると，その episode を開きます．

再生は，残す範囲の終わりで止まります．切り落とす部分から再生を始めたときは，episode の最後まで進みます．

## trim する

=== "mouse"

    バーの下の段にある黄色い端を drag します．映像には，残す範囲の最初か最後の frame が映ります．

=== "キー"

    残したい最初の frame に移動して ++i++ を押し，残したい最後の frame に移動して ++o++ を押します．

残す frame の範囲は，curve のすぐ上の行に出ます．幅に余裕があれば，切り落とす frame の数もバーの中に出ます．切り落とす部分の curve は灰色になります．

正確に切りたいときは，おおまかに drag してから ++comma++ と ++period++ で合わせ，++i++ か ++o++ を押します．

++x++ で，その episode の trim をやめます．episode には，少なくとも 2 frame が残ります．

## 先に旗を付けて，あとで trim する { #flags }

dataset 全体を整えるときは，まず全部の episode をひと通り見て，悪いところに旗だけを付けます．

| キー | 動作 |
|---|---|
| ++b++ | 始まりが悪い：旗を付けて次の episode へ |
| ++e++ | 終わりが悪い：同じ |
| ++n++ ++shift+n++ | 次 / 前の旗へ移動 |

旗は，一覧に `b` と `e` で出ます．もう一度同じキーを押すと外れます．両方が悪い episode では，++b++，++k++，++e++ と押します．

そのあと ++n++ を押すと，旗を付けた episode を順に開きます．始まりの旗なら最初の frame，終わりの旗なら最後の frame が出ます．++i++ か ++o++，または drag で端を決めると，その側の旗は消えます．切らないと決めた場合も同じです．

旗は自分用のメモです．保存しても何も起こりませんが，残っている数を保存の前に知らせます．保存で episode の番号が変わっても，旗は同じ episode に付いたままです．終了しても覚えています．

## 多くの episode をまとめて trim する { #many }

++shift+i++ は多くの episode の始まりを，++shift+o++ は終わりを，同じ frame 数だけ切ります．対象は，その側に旗がある episode，今の episode と同じ task の episode，すべての episode から選びます．[絞り込み](#filter) をしているときは，表示中の episode も選べます．先に，残したい最初か最後の frame に移動しておくと，frame 数が入った状態で開きます．

frame 数は，記録された端から数えます．すでにもっと切ってある部分は，そのままです．短すぎる episode は切りません．++u++ を押すと，まとめて元に戻ります．

## episode を絞り込む { #filter }

++slash++ を押すと，SQL の条件を書く行が開きます．書くのは `WHERE` のあとの部分です．++enter++ を押すと，条件に合う episode だけを表示します．++escape++ で，すべての表示に戻ります．

| 条件 | 表示する episode |
|---|---|
| `seconds < 5 AND NOT deleted` | 5秒より短く，削除の印がないもの |
| `task LIKE '%cube%'` | task にこの文字を含むもの（大文字と小文字は区別しない） |
| `label = 'failure' OR flagged` | 失敗したものと，旗があるもの |
| `seconds < (SELECT avg(seconds) FROM episodes) / 2` | 平均の半分より短いもの |
| `ORDER BY seconds` | すべてを，短い順に |

使える列は次のとおりです．

| 列 | 内容 |
|---|---|
| `episode` | 番号 |
| `task` | 一覧に見えている task |
| `seconds` `frames` | 残す部分の長さ |
| `deleted` `trimmed` `new_task` | 削除，trim，task の変更の印があるか |
| `flagged` `bad_start` `bad_end` | [旗](#flags) があるか．`flagged` はどちらかの旗 |
| `label` | recorder が記録した判定（`success` など）．なければ `NULL` |

書いている間，条件に合う episode の数が右側に出ます．誤りがあれば，その内容が出ます．列の名前は ++right++ で補完できます．条件を直すときは，もう一度 ++slash++ を押します．

絞り込んでいる間は，次のように動きます．

- 前後の episode や旗へ移動するキーは，表示中の episode の中を動きます．
- ++shift+d++ は，表示中のすべてに削除の印を付けます．すべてに付いているときは，外します．
- ++shift+i++，++shift+o++，++shift+t++ では，表示中の episode が最初に選ばれています．
- [split](tools.md#split) には，表示中の番号が入っています．そのまま実行すると，表示中の episode だけの dataset ができます．

絞り込みは，ほかの episode を隠すだけです．**何を表示していても，保存と tool は dataset 全体に対して行います．** 作業中に条件に合わなくなった episode も，一覧に残ります．もう一度絞り込むには，++slash++，++enter++ と押します．保存したあとも，同じ episode を新しい番号で表示します．

## episode を削除する

++d++ で削除の印を付けます．もう一度押すと，印が消えます．すべての episode を削除することはできません．

## task を変える

++t++ を押すと，新しい task を入力できます．下に dataset の task の一覧が出るので，そこから選ぶか（++tab++ で一覧に移ります），新しく書きます．変わるのはその episode だけです．

++shift+t++ では，まとめて変えられます．今の episode と同じ task の episode，すべての episode，[絞り込み](#filter) で表示中の episode から選びます．

## 表示する curve を選ぶ

![curve の一覧](images/curves.png)

++c++ で一覧を開きます．++space++ で1つずつ選び，++a++ で全部を選びます．全部選んである状態で ++a++ を押すと，全部外れます．++enter++ で閉じます．

最初は gripper の curve を表示します．つかみ始めと終わりが一番よく分かるためです．名前に `grip` を含む次元がないときは，state の最初の6つを表示します．

curve の縦の範囲は，episode の中での最小と最大に合わせます．ほとんど動かない curve が大きく見えすぎないように，縦の範囲は，dataset 全体での範囲の 1/10 より狭くしません．curve の名前の横の数字は，今の frame での値で，単位は dataset のままです．

## 取り消す

++u++ で，最後の操作を1つ取り消します．別の episode での操作でも取り消せます．1回の drag は1つの操作です．取り消しの記録は，保存か終了をすると消えます．

## その他のキー

| キー | 動作 |
|---|---|
| ++ctrl+s++ | [保存](saving.md)：dataset を置き換える |
| ++w++ | [名前を付けて保存](saving.md)：新しい dataset を作る |
| ++m++ | dataset 全体の [tool](tools.md) |
| ++question-mark++ | help |
| ++q++ | 終了．path なしで起動したときは，[別の dataset を選ぶ画面](get-started.md#choose)に戻る |
| ++ctrl+c++ | 終了 |
