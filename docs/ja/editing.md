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

## episode を削除する

++d++ で削除の印を付けます．もう一度押すと，印が消えます．すべての episode を削除することはできません．

## task を変える

++t++ を押すと，新しい task を入力できます．下に dataset の task の一覧が出るので，そこから選ぶか（++tab++ で一覧に移ります），新しく書きます．変わるのはその episode だけです．

++shift+t++ では，まとめて変えられます．今の episode と同じ task の episode か，すべての episode かを選びます．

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
| ++q++ または ++ctrl+c++ | 終了 |
