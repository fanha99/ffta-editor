# FFTA Editor: thiết kế

Cửa sổ (`ffta/ui/`, Python + PySide6, tiếng Anh và tiếng Việt) để người khác
cũng mod được mà không cần gõ lệnh. Định dạng file, build và `.fftamod`:
[workspace.md](../workspace.md).

## Quy tắc

- UI chỉ gọi `ffta.workspace`; không có cách đọc hay ghi ROM riêng. Mọi thứ
  sửa trong cửa sổ là file của workspace, nên sửa bằng chương trình khác cũng
  như nhau.
- ROM gốc do người dùng cung cấp và không bao giờ bị ghi.
- Người mod gửi nhau `.fftamod` (chỉ phần đã sửa); người chơi nhận `.bps` hoặc
  `.ips`.
- Game gọi asset theo số thứ tự, nên không xoá asset gốc: sửa đè (mọi chỗ dùng
  id đó đổi theo), thêm cái mới rồi trỏ sang, hoặc gỡ chỗ gọi.
- Mọi trang: ô tìm, **Mới…**, **Nhân đôi**, ba danh sách **Gốc**, **Của bạn**
  (đã thêm), **Đã sửa**. Trang không thêm được thì không có **Của bạn**.
- Cuộn chuột không bao giờ đổi giá trị, chỉ cuộn trang: ô chọn và ô số tạo
  từ `inputs.py`, không dùng thẳng `QComboBox`, `QSpinBox`.

## Các trang

| Trang | Ghi file | File code | Đã boot |
|---|---|---|---|
| Nhiệm vụ | `new_battles.json`, `stats/missions.tsv` | `quests.py`, `questpage.py`, `mapview.py` | một trận viết từ cửa sổ: thắng được; tiền công phái quân: qua công cụ dòng lệnh |
| Trận đấu | `units/units.tsv`, `battles/encounters.tsv` | `shipped.py`, `shippedpage.py`, `unitform.py` | trận mở màn: cấp mới và unit thêm; ô xuất phát: qua công cụ dòng lệnh |
| Cảnh (của bạn) | `scenes/*.json` | `scenedata.py`, `scenepage.py`, `commands.py` | một trận có cảnh mở màn: thắng được; quay mặt, cử chỉ, giữ dáng, đứng lại, góc khung thoại, chạy cùng lúc rồi chờ |
| Cảnh (gốc) | `scripts.txt`, `dialogue.txt` | `gamescenes.py`, `commands.py` | hai câu thoại mới trong cảnh mở màn |
| Thoại, chân dung | `dialogue.txt`, `portraits/` | `pages.py` | qua công cụ dòng lệnh |
| Job, kỹ năng, vật phẩm, unit riêng, tên | `stats/*.tsv`, `names/` | `pages.py`, `jobview.py` | qua công cụ dòng lệnh; tên thành viên clan chưa |
| Danh sách học | `learn.tsv` | `learnpage.py` | kỹ năng thêm vào: hiện trong menu trận và dùng được; loại khác chưa |
| Luật, lịch luật, án phạt | `laws/*.tsv` | `lawdata.py`, `lawspage.py` | lịch; án phạt chưa |
| AI | `ai/*.tsv` | `aidata.py`, `aipage.py` | qua công cụ dòng lệnh |
| Bản đồ thế giới | `world/*.tsv` | `worlddata.py`, `worldpage.py`, `worldmapview.py` | qua công cụ dòng lệnh |
| Bản đồ, bộ tile | `maps/newNN/`, `tilesets/` | `mapsdata.py`, `mapspage.py`, `tilesetpage.py` | map trống từ bộ tile của game, màu trời; địa hình tô trong cửa sổ, map từ ảnh thêm vào chưa |
| Màn hình, sprite, hình phép, bài nhạc | thay file | `mediadata.py`, `mediapage.py`, `spellview.py` | qua công cụ dòng lệnh |

Trang kỹ năng và vật phẩm: `flags` là ô đánh dấu từng bit có tên (bit không tên
giữ nguyên), `property_1..3` là danh sách tên của mã 0..65 (`bitlist.py`). Bit 20
của kỹ năng mới chỉ suy ra từ mã; bit 0 và 2 của vật phẩm chưa thấy nơi đọc.
Năm kỹ năng mà một phản ứng dùng chung bản ghi có dòng ghi rõ điều đó.

Cảnh của bạn: các bước hay dùng có ô riêng; **Lệnh khác…** và **Mọi ô…** mở
form của trang Cảnh gốc (`commands.py`), đủ mọi lệnh trừ `message` (là bước
**Lời thoại**). Bước **Không chờ** mở một nhánh; **Cùng nhánh với bước ngay
trên** nối thêm bước vào nhánh đó, danh sách đóng ngoặc `┌│└` cả nhánh. Nhảy,
nhãn, chờ nhánh, kết thúc và nạp bản đồ không vào nhánh được. Script không ráp
được (kể cả kèm đoạn mở trận) bị từ chối; nhân vật chưa lên bản đồ, `end` trước
trận, unit tạo bằng `spawn_actor` mà không gỡ thì chỉ cảnh báo.

Nút xem: cảnh chạy trên lõi mGBA (`player.py`) hoặc bằng player Python
(`stageplayer.py`, [thiết kế](scene-player.md)).

## Giới hạn

- Trận gốc: ô đặt quân chỉ bớt được. Cảnh của trận có thể tự đặt unit hoặc tự
  nạp map, khi đó sửa vị trí không có tác dụng; trang có cảnh báo.
- Cảnh và script của trận mới là của nhiệm vụ được chép.
- Đổi điều cấm của một luật thì đối tượng về 0. Kho thẻ, hạng antilaw, danh
  sách trạng thái và judge sửa trong file.
- Thêm bản ghi (job, kỹ năng, vật phẩm, unit riêng): chép dòng đang xem; chỉ bỏ
  được dòng cuối khi không file nào dùng. Job mới chỉ cho địch và unit riêng,
  vật phẩm mới tối đa 12
  ([game data](../formats/game-data.md#new-jobs-items-and-abilities)).
- Câu thoại thêm vào lấy số tiếp theo của bank; chỉ bỏ được câu cuối chưa cảnh
  nào dùng. Set sprite và map thêm cũng chỉ bỏ được cái cuối.
- Không thêm được chân dung và tên thành viên clan.
- Danh sách học giữ nguyên độ dài (không thêm, xoá mục). Kỹ năng mới dùng mô
  tả của một kỹ năng có sẵn. Vật phẩm nào dạy mục nào (`stats/grants.tsv`) sửa
  trong file.
- Vị trí, đường đi, kho báu và thẻ của bản đồ thế giới sửa trong file.
- Nhập từ Tiled giữ map trước đó trong `build/removed/`
  ([cách sửa](../tiled.md)).

## Cảnh báo thiếu động tác

Kiểm tra và build cảnh báo (không chặn) unit dùng kỹ năng mà sprite thiếu động
tác hình phép cần: trận sẽ treo
([vì sao](../formats/battle-engine.md)). "Sẽ treo" khi mọi nhánh của hình phép
đều hỏng với mọi vũ khí của job, "treo khi cầm..." khi chỉ với vài loại, "có thể
treo" khi chỉ vài nhánh hỏng. Unit đặc biệt
chỉ ở mức "có thể" (nhiều unit chung một job, không rõ ai có kỹ năng nào). Không xét unit tay không của job có vũ khí. Cặp
(nội dung set, animation, mức) đã
có trong ROM gốc thì im. Code ở `ffta/battle/poses.py`, dữ liệu
`ffta/gfx/spells/poses.json` (.exe không phân tích code).

## Chưa có

- Vẽ tile trong cửa sổ; cảnh không đi kèm trận.
- Nhánh có nhảy hoặc nhãn bên trong vẫn là dòng lệnh rời. Cử chỉ chọn bằng
  số, chưa có tên. Bản đồ ở bước không tính `place5`, `teleport`. Cảnh viết
  bằng lệnh ngoài các bước hay dùng chưa boot.
- Gộp hai `.fftamod` (để sau).
- BPS chép từ ROM gốc, để patch mang ít dữ liệu gốc hơn.
