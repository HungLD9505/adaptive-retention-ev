# Nguồn công thức và phương pháp

Bản chiếu đặt nhãn tác giả–năm ở footer của slide dùng phương pháp hoặc công thức từ tài liệu ngoài. Nhãn mở được nguồn gốc. Mục thesis giúp tra cách triển khai trong thí nghiệm.

| Vị trí | Nội dung và phạm vi nguồn |
| --- | --- |
| 19 | Mean scaling theo Chronos. Cửa sổ hợp lệ ban đầu và giá trị dự phòng là quy ước của nhóm. [Ansari et al. (2024), §3.1](https://arxiv.org/abs/2403.07815) |
| 24 | Phân rã DLinear theo xu hướng và phần dư. Kernel 5 và đường đi của mask ở deck thuộc bản triển khai của nhóm. [Zeng et al. (2023)](https://arxiv.org/abs/2205.13504) |
| 25 | Bài Cho và cộng sự giới thiệu GRU. Triển khai của nhóm dùng quy ước PyTorch, áp dụng reset gate sau phép chiếu trạng thái ẩn. [Cho et al. (2014)](https://aclanthology.org/D14-1179/) · [PyTorch GRU](https://docs.pytorch.org/docs/stable/generated/torch.nn.GRU.html) |
| 27, 32 | Nguồn cho sai số tương đối và geometric mean. Dùng M1 làm mốc và lấy trung bình log làm mục tiêu tuning là thiết lập của đề tài. [Davydenko & Fildes (2013)](https://doi.org/10.1016/j.ijforecast.2012.09.002) |
| 23, 28 | Nguồn cho MAE chuẩn. Mask nhãn và mẫu số an toàn là chi tiết triển khai của nhóm. [Hyndman & Koehler (2006)](https://robjhyndman.com/papers/mase.pdf) |
| 23, 28 | Adam theo Kingma và Ba. Gradient của masked MAE cộng penalty được suy ra từ hàm mục tiêu của đề tài. [Kingma & Ba (2015), Algorithm 1](https://arxiv.org/abs/1412.6980) |
| 30 | Seasonal naive dùng quan sát ở cùng vị trí trong chu kỳ. Fallback từ tuần về ngày là quy ước của nhóm. [Hyndman & Athanasopoulos (2021), §5.2](https://otexts.com/fpp3/toolbox.html) |
| 38 | Phạt khoảng cách bình phương đến trọng số Source theo L2-SP. Nhóm dùng masked MAE làm hạng dự báo. [Li et al. (2018)](https://proceedings.mlr.press/v80/li18a.html) |
| 39 | One-SE theo Hastie và cộng sự. Nhóm áp dụng để chọn penalty lớn nhất còn trong ngưỡng trên Development. [Hastie et al. (2009)](https://link.springer.com/book/10.1007/978-0-387-84858-7) |
| 46 | Tương quan hạng Spearman. Các đặc trưng của trạm và biến gain theo định nghĩa của đề tài. [Spearman (1904)](https://www.jstor.org/stable/1412159) |

Slide 40–41 trình bày thiết lập của nhóm: lịch phạt fixed, phép thử mượn hệ số và lịch adaptive bằng nội suy log–log theo thesis Eq. (4.7). Tỷ số log M7/M3 ở slide 44 là cách định nghĩa lợi ích theo trạm của nhóm. Giữ tham chiếu thesis để tra hai định nghĩa này.

[Bản source thesis bổ sung citation](../AIP491-G10-thesis-formula-citations/) ghi rõ quy ước GRU trong triển khai ở §2.2, đặt nguồn cạnh L2-SP ở §4.3, one-SE ở §4.4, seasonal naive ở §4.5 và MAE ở §5.2. Các nguồn đã có cho scale, DLinear, TPE, geometric mean, sign test, Holm và Spearman được giữ.
