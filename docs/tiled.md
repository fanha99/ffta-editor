# Sửa bản đồ bằng Tiled

Làm theo đúng trang này thì file nhập lại được. Khi file sai, lệnh nhập từ chối,
nói lý do và không ghi gì.

## Quy trình

1. Trang **Bản đồ** trong FFTA Editor → chọn map → **Xuất sang Tiled**.
2. Sửa trong Tiled, lưu bằng **Ctrl+S** (giữ nguyên định dạng `.tmx`).
3. Quay lại → **Nhập từ Tiled…** → chọn `map.tmx` vừa lưu.
4. Đọc dòng thông báo dưới cửa sổ (xem [Sau khi nhập](#sau-khi-nhập)).

Muốn giữ map gốc thì bấm **Sao thành bản đồ mới** rồi xuất bản sao.

Không dùng cửa sổ thì:

```sh
python -m ffta.field.tmx export <workspace>/maps/001 <thư mục Tiled>
python -m ffta.field.tmx import <thư mục Tiled>/map.tmx <workspace>/maps/001
```

## Làm map mới hoàn toàn

Tiled không tự tạo map: bắt đầu từ một ảnh mặt đất, rồi mới sửa trong Tiled.

1. **Vẽ ảnh mặt đất** 512x512 PNG. Ô đứng (x, y) ở độ cao h là hình thoi 32x16
   có tâm tại `(256 + 16*(x−y), 244 + 8*(x+y) − 8*(h−2))`, x và y từ 0 đến 15.
   Vùng trong suốt để trống.
2. **Tạo map:**
   - Đất phẳng: trang **Bản đồ** → điền *Vùng ô đứng được* (x0 y0 x1 y1) →
     **Bản đồ mới từ ảnh…**. Các ô trong vùng cao 2, ngoài vùng không có ô.
   - Có cao thấp: dùng lệnh, với file độ cao 16 dòng x 16 số (0 là không có ô):

     ```sh
     python -m ffta.field.picmap <rom> dat.png <workspace>/maps/new01 0 0 15 15 --heights cao.txt
     ```

     `new01` phải chưa có (đã có thì dùng `new02`…).
3. **Xuất sang Tiled** như thường: thêm nhà cây trên `props`, vẽ hình che trên
   `hide_props`, đặt cờ nước / không đứng được ở `terrain`.
4. **Dùng trong game:** mục **Nhiệm vụ**, danh sách **Của bạn**, chọn map này cho trận.

Nên biết:

- Định độ cao ngay ở bước 2. Đổi độ cao sau này ở `terrain` không dời phần
  `hide_ground` đã tạo theo độ cao cũ.
- Cạnh đứng của ô cao phải tự vẽ trong ảnh; ô cao muốn che nhân vật phía sau thì
  cần thêm hình chữ nhật ở `hide_props`.
- Ảnh càng ít màu thì càng còn nhiều bảng màu trống cho hình thêm sau.
- Sao một map có sẵn rồi xoá hết cũng được, nhưng bảng màu và ô của map cũ vẫn
  chiếm chỗ.

## Không được đổi

- Kích thước map (64x64 ô), cỡ ô (8x8), kiểu orthogonal, không bật Infinite.
- Tên hai lớp tile `ground` và `props`. Không thêm lớp tile hay lớp object khác.
- Không đặt Offset cho lớp `ground`, `props` (lệnh nhập bỏ qua, hình không dời).
- Không xoay ô (phím **Z**). Lật thì được (**X**, **Y**).
- Giữ `tileset.png` nằm cạnh `map.tmx`, không sửa trực tiếp file này.
- Thuộc tính `home`, `cell` của các object: đừng sửa.

## Các lớp

| Lớp | Là gì | Sửa thế nào |
|---|---|---|
| `ground` | mặt đất | tô ô |
| `props` | nhà, cây, đá | tô ô |
| `hide_ground` | phần mặt đất che nhân vật phía sau | hình chữ nhật |
| `hide_props` | phần vật thể che nhân vật phía sau | hình chữ nhật |
| `terrain` | độ cao và cờ từng ô đứng | đổi tên hình thoi |

Ba lớp dưới đang tắt: bấm con mắt trong bảng **Layers** để bật. Để thấy tên:
**View → Show Object Names → Always Show**.

## Vẽ hình

- Chọn lớp `ground` hoặc `props`, lấy ô từ bảng **Tilesets**, hoặc bấm giữ chuột
  phải quét một vùng trên map để lấy làm mẫu.
- Xoá ô ở `ground` thì chỗ đó trong suốt.
- **Lấy từ map khác:** xuất map kia, mở cả hai trong Tiled, quét mẫu bên này,
  dán bên kia.
- **Hình tự vẽ:** **New Tileset** từ một file PNG, ô 8x8, đặt ngoài `tileset.png`
  của map.

Giới hạn của game:

- Mỗi ô 8x8 tối đa **15 màu** (cộng trong suốt). Quá thì lệnh nhập từ chối.
- Cả map có **8 bảng màu**, map gốc đã dùng gần hết. Ô không khớp bảng nào sẽ
  lấy màu gần nhất.
- Số ô hình khác nhau không quá 1024 (tính cả phần game giữ sẵn). Ô đã thêm
  không tự bị bỏ; nhập quá nhiều lần bản nháp thì làm lại từ bản sao sạch.
- Ô chuyển động (nước, lửa) lấy từ map khác sẽ đứng yên.

## Dời nhà, cây

Phải dời **cả hình lẫn hình chữ nhật che**, cùng một đoạn, theo lưới ô đứng:

| Đi một ô đứng | Pixel (ngang, dọc) | Ô 8x8 |
|---|---|---|
| x + 1 | +16, +8 | 2 phải, 1 xuống |
| y + 1 | −16, +8 | 2 trái, 1 xuống |

Cộng các bước này lại được, ví dụ `+32, 0` hoặc `0, +16`. Đoạn như `+16, 0` hay
`+8, +8` bị từ chối.

1. Trên lớp `props`: chọn vùng hình, cắt (**Ctrl+X**), dán đúng chỗ mới.
2. Trên lớp `hide_props`: chọn các hình chữ nhật của vật đó, kéo (giữ **Ctrl** để
   bám lưới) đúng đoạn vừa dời.
3. Không sửa tên: lệnh nhập tự tính ô đứng mới. Độ cao trong tên giữ nguyên, nếu
   chỗ mới cao thấp khác thì tự sửa số thứ ba.

Chép từ map khác cũng vậy: hình chữ nhật dán vào phải lệch so với chỗ cũ đúng
một số ô đứng.

## Vật mới cần che nhân vật

Trên lớp `hide_props`, vẽ hình chữ nhật (**Insert Rectangle**) trùm lên vật, đặt
**Name** là `x,y,độ cao`:

- `x,y`: ô đứng mà vật đặt chân lên (0..15, xem thuộc tính `cell` của hình thoi
  ở đó);
- `độ cao`: độ cao mặt đất của ô cộng chiều cao của vật (mỗi bậc 8 pixel), tối
  đa 31.

Ví dụ `5,6,6`: đứng ở ô (5,6), đất cao 2, vật cao 4.

Một khối 16x8 nhận tên của hình chữ nhật phủ lên **điểm giữa** nó; hai hình
chồng nhau thì hình vẽ sau thắng. Hình chữ nhật không được xoay.

## Độ cao

Lớp `terrain`: chọn hình thoi, sửa **Name**.

| Name | Nghĩa |
|---|---|
| `7` | cao 7 |
| `7/2` | cao 7, cờ 2 |
| `0` | không có ô đứng |

Độ cao 0..31. Cờ cộng lại được: 1 không đứng được, 2 nước, 4 mode 4, 8 ngoài
cuộc chơi.

- Đừng thêm, chép hay xoá hình thoi. Kéo đi cũng không có tác dụng.
- Đổi độ cao không đổi hình nền; hình thoi vẽ lại đúng chỗ ở lần xuất sau.
- Chỉ tên đã đổi được đọc, nên độ cao tô trong FFTA Editor sau khi xuất không bị
  ghi đè.

## Sau khi nhập

- **N ô mới:** số ô hình thêm vào map.
- **M ô bị đổi màu:** khác 0 nghĩa là hết bảng màu; xem hình trên trang Bản đồ,
  nếu xấu thì vẽ lại bằng màu map đang có.
- Nhập không Undo được. Map trước khi nhập nằm ở
  `build/removed/before-import-…`; chép các file trong đó về `maps/…` để quay
  lại.
- Xuất lại thì bản `map.tmx` cũ được chuyển sang `build/removed/tiled-…`.

Sau cùng bấm kiểm tra và xuất mod rồi chơi thử. Map sửa bằng Tiled **chưa được
thử trong giả lập**, nhất là phần che khuất sau khi dời.
