# AIP491 G10 — Đối chiếu luận văn cũ và mới, phân công nội dung bảo vệ

**Đề tài:** Adaptive Transfer Learning for Cold-Start Electric Vehicle Charging Demand Forecasting

**Bản đối chiếu:** nghiên cứu retention/fusion cũ và nghiên cứu cold-start thống nhất trong luận văn FPT mới.

## 1. Phiên bản và phạm vi

| Tài liệu | Mốc sử dụng |
|---|---|
| Luận văn cũ | Nghiên cứu retention/fusion tại revision **0167b51**, thuộc đợt rà soát luận văn PR #133. [Luận văn cũ](https://github.com/HungLD9505/adaptive-retention-ev/tree/0167b5189ed519490ba8361a70e0656c6d7e5850/report/AIP491-G10-thesis) · [PR #133](https://github.com/HungLD9505/adaptive-retention-ev/pull/133) |
| Slide bảo vệ cũ | Deck gốc của nhóm, **64 slide**. Các số slide trong tài liệu này là vị trí thực trong deck gốc, tính từ trang bìa. Deck không có trong hai revision GitHub đối chiếu, nên các mục bên dưới dẫn chương thesis và bằng chứng tương ứng trên GitHub. |
| Luận văn mới | Bản FPT trên **main tại a167d94**, sau PR #154 ngày 11/12/2026. [Luận văn FPT](https://github.com/HungLD9505/adaptive-retention-ev/tree/a167d941924129a5f0c11f52ff5cc1c83b5a5217/report/AIP491-G10-thesis-fpt) · [PR #143](https://github.com/HungLD9505/adaptive-retention-ev/pull/143) · [PR #154](https://github.com/HungLD9505/adaptive-retention-ev/pull/154) |
| Số liệu mới | Bảng sinh từ các lần chạy Final đã khóa. [UrbanEV Final](https://github.com/HungLD9505/adaptive-retention-ev/releases/tag/runs-final-urbanev-v1) · [CHARGED Final](https://github.com/HungLD9505/adaptive-retention-ev/releases/tag/runs-final-charged-v1) · [Analysis plan](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/docs/data/COLDSTART_ANALYSIS_PLAN.md) |

## 2. Tóm tắt để thống nhất trước khi sửa slide

| Nội dung | Thesis và deck cũ | Thesis FPT mới |
|---|---|---|
| Bài toán | Dự báo điểm điện năng 24 giờ tới từ lịch sử ngắn tại một trạm. | Giữ bài toán 24 đầu ra theo giờ và cách mô phỏng cold start. |
| Lịch sử ban đầu | 7, 14 và 28 ngày. | 1, 2, 4, 7, 14, 28 và 56 ngày. |
| Phạm vi thực nghiệm | RQ1 dùng 12 UrbanEV Development. Retention/fusion lịch sử dùng 90 ID chọn trước qua bảy nhóm. Follow-up fusion dùng 46 Development ID ở 14 ngày. | Một giao thức Final với 261 UrbanEV, 252 CHARGED gộp năm thành phố và 183 CHARGED-SZH. Báo riêng từng đơn vị và từng mức lịch sử. |
| Backbone chính | GRU cho cả hai bộ dữ liệu. | DLinear cho UrbanEV và GRU cho CHARGED, dựa trên điểm tuning của M7 trên Development. |
| Retention | Khoảng cách giữa biểu diễn ẩn của source và target. | L2-SP kéo toàn bộ trọng số target về trọng số nguồn. |
| Adaptive | Đổi hệ số theo sai số ghép cặp trong block. Fusion theo Fixed-share là một cơ chế riêng. | M9 lấy hệ số từ lịch theo số ngày đã tích lũy. RQ3 phân tích lợi ích theo trạm. |
| Đối chứng và kết luận | Điểm nổi bật là lợi ích source initialization. Các kết quả adaptive phụ thuộc đối chứng và còn bất định. | Có seasonal naive, target-only, frozen và Chronos-2 trong cùng giao thức. Chronos-2 đứng đầu. Fine-tuning có lợi so với target-only. L2-SP mạnh thiếu lợi ích, còn L2-SP nhẹ có lợi trong một số cấu hình CHARGED. |
| Chấm và thống kê | MAE kWh, ngày đủ nhãn và kiểm tra bootstrap trong các thí nghiệm retention/fusion. | MAE kWh theo trạm, relative MAE so daily naive, geometric mean, hiệu ứng median ghép cặp, sign test và Holm. |

[Giải thích thiết kế lại và phạm vi thí nghiệm #139](https://github.com/HungLD9505/adaptive-retention-ev/issues/139) · [Chương 5 mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2005%20-%20Result%20analysis.tex)

### Bảng số liệu lịch sử để nhận diện nội dung cần thay

| Phép so sánh trong thesis cũ | Kết quả cũ | Bảng hoặc phân tích dùng ở thesis mới |
|---|---|---|
| RQ1, source initialization trên 12 UrbanEV Development | Giảm MAE **33,35% / 31,64% / 29,80%** ở 7/14/28 ngày, lần lượt có **12/12, 12/12, 11/12** trạm cải thiện. | M7 so M3 trên ba nhóm Final, trong cùng giao thức với seasonal naive, frozen và M11. |
| RQ2, confidence selector lịch sử | Thắng Fixed ở **9/21** tổ hợp và Online-best ở **11/21**. Với mỗi đối chứng, cả 18 khoảng tính được đều chứa 0 và ba khoảng UrbanEV không xác định. | M8, M9 và M8′ so với M7 hoặc đối chứng thích hợp, bằng hiệu ứng ghép cặp, sign test và Holm. |
| RQ3, fusion lịch sử | Adaptive thắng Single Fixed ở **18/21** tổ hợp và thắng static fusion ở **12/21**. | RQ3 mới phân tích log ratio theo từng trạm và liên hệ với đặc trưng prefix. |
| RQ3, fusion follow-up 46 ID | Giảm **0,6653%** so với Single Fixed và **0,3610%** so với static. Hai khoảng danh nghĩa 97,5% đều chứa 0. | Thay cụm slide follow-up bằng kết quả three-unit Final và đồ thị negative transfer của RQ3 mới. |

[RQ1 cũ theo từng trạm](https://github.com/HungLD9505/adaptive-retention-ev/blob/0167b51/docs/reports/issue99-history-review-20261110/cells.csv) · [Retention lịch sử](https://github.com/HungLD9505/adaptive-retention-ev/blob/0167b51/report/full-results.csv) · [Fusion lịch sử](https://github.com/HungLD9505/adaptive-retention-ev/blob/0167b51/docs/reports/issue99-full-scope-20261110/group-results.csv) · [Fusion follow-up](https://github.com/HungLD9505/adaptive-retention-ev/blob/0167b51/docs/reports/issue119-confirmation-20261113/results.json)

## 3. Phân công bảo vệ đã chốt

| Thứ tự | Thành viên | Nội dung chính | Điểm bàn giao |
|---|---|---|---|
| 1 | **Nguyễn Hữu Đức — HE182577** | Mở bài, Abstract khi giới thiệu kết quả tổng quan, Introduction, Problem Statement, Related Work, Research Gap, RQ1–RQ3 và phạm vi. | Đặt rõ câu hỏi theo một trạm có ít lịch sử, rồi bàn giao cho phần tạo dữ liệu và giao thức đánh giá. |
| 2 | **Trần Mạnh Hùng — HE186150** | Dữ liệu, xử lý, kiểm tra chất lượng, chia theo trạm và thời gian, scale, mask, calendar, cửa sổ, workflow replay, điều kiện giờ được chấm. | Chốt tensor lịch sử, calendar và nhãn được phép dùng tại thời điểm dự báo. |
| 3 | **Lương Đức Hùng — HE190143** | Chọn backbone, forward pass, source training, target adaptation, baseline, tuning và kết quả **RQ1**. | Chốt kết quả của plain fine-tuning, rồi chuyển sang câu hỏi có nên giữ mô hình gần source hơn bằng L2-SP. |
| 4 | **Nguyễn Mạnh Quyền — HE180285** | L2-SP, chọn và cập nhật $\lambda$, metric và thống kê, kết quả **RQ2–RQ3**, ablation, limitations, future work và conclusion. | Trả lời ba RQ, nhắc lại phạm vi áp dụng và hạn chế của bằng chứng. |

Phân công trên dùng cho **bảo vệ**. Vai trò thực hiện nghiên cứu được ghi ở các issue/PR. Đức tham gia tooling và tuning UrbanEV. Đức Hùng tham gia tuning CHARGED, ghép cửa sổ và kiểm tra provenance. Mạnh Hùng tham gia review và chạy Final. Quyền dẫn thiết kế mới và tổng hợp thesis. [Phân công #147](https://github.com/HungLD9505/adaptive-retention-ev/issues/147) · [Bảng công việc #148](https://github.com/HungLD9505/adaptive-retention-ev/issues/148) · [PR ghép cửa sổ và provenance #144](https://github.com/HungLD9505/adaptive-retention-ev/pull/144) · [PR tuning #150](https://github.com/HungLD9505/adaptive-retention-ev/pull/150) · [Lượt Final của Mạnh Hùng](https://github.com/HungLD9505/adaptive-retention-ev/issues/148#issuecomment-7598254271)

### 3.1. Nguyễn Hữu Đức — Abstract, Introduction, Problem và Research Questions

| Slide cũ | Thesis và nội dung slide cũ | Nội dung trình bày theo bản mới |
|---|---|---|
| 4–6 — Bài toán | Tại nửa đêm, dự báo 24 giá trị kWh. Cold start có 7/14/28 ngày. | **Giữ sơ đồ 24→24.** Nêu $k\in\{1,2,4,7,14,28,56\}$, lịch sử này chỉ có ở đầu replay. Cửa sổ đưa vào DLinear/GRU vẫn dài 24 giờ. |
| 7–9 — Related work và gap | Các nghiên cứu transfer thúc đẩy câu hỏi giữ biểu diễn nguồn và khi nào nên đổi hệ số theo sai số. | **Sửa lập luận.** Thiếu lịch sử làm target-only khó học. Source cùng thành phố cung cấp điểm khởi tạo. Chronos-2 cung cấp một đối chứng zero-shot mạnh. Thiếu bằng chứng từ một giao thức chung về chọn phương pháp, mức penalty và khác biệt giữa các trạm. |
| 10 — RQ1 | Source-initialized GRU có thắng target-only GRU đã hiệu chỉnh? | Với $k$ ngày lịch sử, **fine-tuning từ source cùng thành phố** có tốt hơn seasonal naive, target-only hoặc Chronos-2 không? Frozen là đối chứng cho giá trị của việc cập nhật target. |
| 10 — RQ2 | Confidence-guided retention có thắng Fixed và Online-best? | Hệ số **L2-SP** nên mạnh đến đâu? Có lợi khi thay đổi theo lượng dữ liệu không? Hệ số từ dataset khác có dùng được không? |
| 10 — RQ3 | Adaptive fusion có thắng static fusion với cùng hai dự báo? | Trạm nào hưởng lợi hoặc bị giảm chất lượng sau transfer? Bốn đặc trưng đo ở prefix có liên hệ gì với lợi ích quan sát được? |
| 12 — Contribution | So sánh hai GRU, kiểm tra confidence switching và forecast weighting. | **Thay slide.** Nêu một giao thức Final chung, hai dataset, bảy mức lịch sử, kiểm tra độ nhạy L2-SP và phân tích station-level. Đây là đóng góp thực nghiệm. |

**Các ý cần nói**

- **Motivation:** một tuần chỉ chứa tối đa một lần quan sát mỗi thứ trong tuần. Một ngày có thể rất bất thường. Hai lựa chọn cần đưa lên bàn cân là học từ source cùng thành phố và dùng một foundation model đã pretrain.
- **Abstract nói trong một slide:** 696 trạm Final, 7 mức lịch sử, 90 hoặc 92 ngày replay. Fine-tuning có lợi so với target-only, Chronos-2 đứng đầu, và ưu thế của L2-SP phụ thuộc nhóm.
- **Related work:** Banda et al. thúc đẩy việc kiểm tra ngay từ 1–4 ngày. Gowda et al. nghiên cứu transfer và meta-learning cho tải tổng hợp. Ali et al. dự báo xác suất theo site với thiết lập hai tuần. Zafar et al. dùng clustering để chuyển giao. Các tham chiếu này đặt bối cảnh, còn kết luận của nhóm đến từ so sánh cùng giao thức Final.
- **Phạm vi:** dự báo điểm day-ahead theo giờ. Cold start được mô phỏng từ trạm hiện hữu. Hai dataset huấn luyện riêng. Phép kiểm tra xuyên dataset mang sang **hệ số $\lambda$ hoặc hướng liên hệ thống kê**, tùy RQ.
- **Câu nối sang Mạnh Hùng:** “Để so sánh được các lựa chọn trên, trước hết cần chốt một trạm có dữ liệu gì tại thời điểm phát dự báo, và giờ nào được tính vào kết quả.”

[Nguồn chính cho phần Đức — Chương 1 mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2001%20-%20Introduction.tex) · [Abstract mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Preamble/abstract.tex) · [Danh mục tài liệu tham khảo](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/references.bib)

### 3.2. Trần Mạnh Hùng — Data Processing và Experimental Protocol

| Slide cũ | Thesis và nội dung slide cũ | Nội dung trình bày theo bản mới |
|---|---|---|
| 14–24 — Datasets và hourly data | UrbanEV station-raw 5 phút, CHARGED hourly, cộng 12 mẫu UrbanEV để ra kWh của một giờ. | **Giữ quy tắc tổng hợp 12/12.** UrbanEV có kWh ước tính từ thông tin sạc. CHARGED site là cụm charger. Khoảng 11,7% giá trị của CHARGED do publisher điền hoặc nội suy. |
| 25–29, 33–36, 41 — Split và độ phủ | Bảng eligibility và cohort ở 7/14/28 ngày, theo các nghiên cứu riêng của thesis cũ. | **Thay bằng bảng sau lọc và timeline mới.** Lọc trạm không có quan sát, chuỗi hằng, chuỗi trùng, trạm thiếu giờ có thể chấm và trạm có M1 MAE bằng 0. Hash ID theo split khoảng 60/20/20. ID từng thuộc Final cũ được đưa vào Source. |
| 30 — P95 | Target chia cho P95 của các giờ hợp lệ trong prefix. | **Đổi thành mean absolute scaling theo Chronos gốc.** Source lấy giờ hợp lệ trước $T_0$. Target lấy giờ hợp lệ của $k$ ngày đầu và dùng scale đó trong replay. |
| 31–32, 37–39 — Mask và feature | X lịch sử $24\times7$, calendar tương lai $24\times5$, sin/cos giờ và thứ, cờ cuối tuần. | **Giữ phân biệt zero và missing bằng mask.** Đổi lịch sử thành $24\times2$. Calendar thành vector 32 chiều gồm one-hot giờ bắt đầu 24, one-hot thứ 7 và cờ ngày lễ 1. |
| 40–42 — Replay và điều kiện chấm | Phát dự báo theo ngày. Phép chấm dùng ngày có đủ 24 nhãn. | **Phát mỗi ngày, chấm theo giờ ghép được.** Cùng một giờ chỉ vào bảng điểm khi nhãn và quan sát lag 24 giờ đều hợp lệ. Training window trượt một giờ. Nhãn của ngày $d$ chỉ được dùng từ ngày sau. |

| Dữ liệu cần trình bày | UrbanEV | CHARGED |
|---|---:|---:|
| Khoảng thời gian | 01/09/2022–28/02/2023 | 01/04/2023–30/09/2023 |
| Mốc cắt $T_0$ | 01/12/2022 | 01/07/2023 |
| Replay | 90 ngày | 92 ngày |
| Trạm sau lọc | 1.495 | 2.260 |
| Source / Development / Test | 949 / 285 / 261 | 1.399 / 426 / 435 |
| Nhóm báo cáo | 261 UrbanEV | 252 trạm thuộc AMS/JHB/LOA/MEL/SPO và 183 CHARGED-SZH |

**Các ý cần nói**

- **Hai chiều chia dữ liệu:** chia theo **trạm** để tách Source, Development, Test. Cắt theo **thời gian** để source chỉ học trước $T_0$ và replay chỉ dùng dữ liệu đã xuất hiện trước lúc phát.
- **Giờ 0 và giờ thiếu:** 0 kWh quan sát được có mask 1. Giờ thiếu dùng 0 làm vị trí thế chỗ trong tensor với mask 0. Nhãn thiếu được mask khỏi loss và phép chấm.
- **Công thức scale:**

  $$
  c_s=\frac{1}{\lvert V_s\rvert}\sum_{t\in V_s}\lvert y_{s,t}\rvert,\qquad
  \tilde y_{s,t}=y_{s,t}/c_s.
  $$

  Nếu $V_s$ rỗng hoặc toàn số 0, đặt $c_s=1$. Dẫn **Ansari et al., Chronos (2024)** cho mean absolute scaling. Dẫn Chương 3 và pipeline GitHub cho miền fit scale trong thesis.
- **Số cặp training:** một cửa sổ cần 48 giờ. Với $24k$ giờ và bước trượt 1 giờ, có $P(k)=24(k-2)+1$ vị trí khi $k\ge2$. Với $k=2$ có một vị trí. Với $k=1$ có 0 vị trí, nên M3 không có hàng điểm ở mức này.
- **Replay một ngày:** cập nhật từ lịch sử đã đến → phát 24 dự báo → mở nhãn ngày dự báo để chấm → từ ngày tiếp theo mới dùng nhãn để học. Lúc phát, giờ bắt đầu là nửa đêm. Trong các cửa sổ train, giờ bắt đầu thay đổi.
- **Ví dụ trên slide:** dùng một timeline minh họa đã đánh dấu ba lớp **giờ hợp lệ**, **giờ thiếu**, **giờ đủ điều kiện chấm**. Số scale và tensor của trạm 1001 trong deck cũ thuộc pipeline P95.
- **CHARGED-SZH:** giữ thành nhóm báo cáo riêng. Calibration $\lambda$ dùng năm thành phố còn lại. Mẫu tuning mô hình CHARGED vẫn có 19 trạm Shenzhen trong 50 trạm Development.
- **Câu nối sang Đức Hùng:** “Mỗi lần phát, mô hình học của nhóm nhận 24 bước năng lượng và mask, cùng một vector lịch 32 chiều. Tiếp theo là cách chọn backbone nào đọc các đầu vào đó.”

[Nguồn chính cho phần Mạnh Hùng — Chương 3 mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2003%20-%20Data%20processing.tex) · [Cold-start pipeline](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/docs/data/COLDSTART_PIPELINE.md) · [Chuẩn bị cohort #141](https://github.com/HungLD9505/adaptive-retention-ev/issues/141)

### 3.3. Lương Đức Hùng — Backbone, Tuning, Training và RQ1

| Slide cũ | Thesis và nội dung slide cũ | Nội dung trình bày theo bản mới |
|---|---|---|
| 11, 43 — Vì sao chọn GRU | GRU transfer xếp hạng 1 ở benchmark A và 3 ở B, tại bốn trạm UrbanEV. | **Thay bằng bảng TPE theo dataset.** Điều kiện chọn là điểm mean log relative error của M7 thấp nhất trên Development, với cùng ngân sách cho GRU, LSTM và DLinear. |
| 44–47 — Input và GRU | Trạm 1001, GRU hai layer hidden 64, 52.376 tham số, lịch tương lai flatten, Softplus. | **Vẽ lại hai đường forward.** UrbanEV dùng DLinear và đưa mask trực tiếp vào head. CHARGED dùng GRU theo triển khai cold-start. Head chung cho từng recipe gồm Linear → ReLU → Linear, xuất 24 giá trị rồi đổi về kWh và chặn dưới ở 0. |
| 48, 51 — Pretrain và fine-tune | Source và target theo các ngân sách epoch của nghiên cứu cũ. | Source pretrain theo thành phố. UrbanEV 2 lượt, CHARGED 8 lượt. Target dùng số bước đầu và số bước mỗi ngày đã được tuning. Optimizer giữ trạng thái giữa các ngày. |
| 50 — Đối chứng | Bảng đối chứng xoay quanh cách khởi tạo GRU và giữ biểu diễn. | **Thay bằng bảng M1/M2/M3/M5/M7/M11 cho RQ1.** M5 giúp phân biệt dùng source nguyên trạng với việc thích nghi ở target. |
| 52 — Kết quả | MAE giảm 29,80–33,35% trên 12 UrbanEV Development. | **Thay bằng bảng Final mới trên ba đơn vị đánh giá.** Tách rõ hiệu ứng M7 so M3 và vị trí của Chronos-2. |

**Bảng bắt buộc khi giải thích chọn model**

| Dataset | DLinear | GRU | LSTM | Backbone được chọn |
|---|---:|---:|---:|---|
| UrbanEV | **−0,3892** | −0,3801 | −0,3813 | **DLinear** |
| CHARGED | −0,2783 | **−0,2998** | −0,2672 | **GRU** |

- **Thiết kế tuning:** Optuna TPE, 15 trial mỗi study, 50 Development IDs mỗi dataset, objective trên $k\in\{2,7,28\}$. Điểm bảng là **mean log relative error**, càng thấp càng tốt. Source epochs thử trong $\{1,2,4,8\}$.
- **UrbanEV:** DLinear thắng hẹp. Trong triển khai, trend là moving average kernel 5. Phần dư bằng chuỗi trừ trend. Hai ánh xạ tuyến tính 24→24 được cộng, sau đó ghép mask và calendar vào head. Dẫn **Zeng et al. (2023)** cho decomposition. Dẫn Phụ lục B cho kernel 5 vì kernel 25 dài hơn input 24.
- **CHARGED:** GRU thắng DLinear khoảng 0,0216 theo objective đã định. Recipe transfer chọn hidden **128**. Recipe M3 dùng cùng họ GRU nhưng chọn hidden **64** và learning rate riêng. Khi trình bày RQ1, gọi đây là so sánh hai recipe đã tuning theo cùng giao thức.
- **GRU khi nói về code:** Chương 2 trình bày GRU lý thuyết theo Cho et al. Runner mới dùng GRU theo batch trạm, với candidate dạng $n_t=\tanh(n_x+r_t\odot n_h)$ và cập nhật $h_t=(1-z_t)n_t+z_t h_{t-1}$. Theo ký hiệu **$z_t$ của code**, gần 1 nghĩa là giữ trạng thái cũ. Nếu đặt công thức cạnh code, ghi rõ quy ước này để tránh trộn với **$u_t$ của Chương 2**, là tỷ lệ thay bằng candidate.
- **Forecast head:** nối đặc trưng backbone với calendar, lớp ẩn ReLU rộng 64 và lớp ra 24 chiều. Gọi công thức head là kiến trúc của thesis. Trích **Ben Taieb et al.** cho dự báo nhiều bước trực tiếp.
- **Chronos-2:** M11 đọc lịch sử khả dụng đến ngày trước, giữ missing trong context, dùng median của phân phối dự báo và chặn âm ở 0. Context dài dần theo replay. Dẫn **Ansari et al. (2025)** cho Chronos-2. Với MAE, median là điểm dự báo tối ưu cho expected absolute error.

| Recipe | Learning rate xấp xỉ | Bước đầu | Bước mỗi ngày |
|---|---:|---:|---:|
| UrbanEV transfer — DLinear | $1,1\times10^{-4}$ | 50 | 20 |
| UrbanEV M3 — DLinear | $1,3\times10^{-3}$ | 100 | 10 |
| CHARGED transfer — GRU 128 | $1,1\times10^{-4}$ | 200 | 10 |
| CHARGED M3 — GRU 64 | $1,0\times10^{-3}$ | 100 | 20 |

**Bảng RQ1 nên dùng trên slide**

| Đơn vị đánh giá | M7 giảm lỗi so với M1 | M7 giảm lỗi so với M3 | M7 có lỗi cao hơn M11 |
|---|---:|---:|---:|
| UrbanEV | 31–33% | 6,7–12,3% | 4,6–5,6% |
| CHARGED năm thành phố | 21–27% | 18,0–35,8% | 19,8–33,3% |
| CHARGED-SZH | 28–32% | 4,5–10,4% | 10,7–14,8% |

- **Cách đọc:** đây là khoảng **hiệu ứng tại trạm điển hình** qua các $k$ áp dụng được. M3 chỉ có từ $k=2$. Bộ kết quả **29,80–33,35%** thuộc nghiên cứu cũ, khác cohort, metric tổng hợp và backbone.
- **Thông điệp:** lợi ích transfer giảm khi target có nhiều dữ liệu hơn, vẫn còn ở 56 ngày. Chronos-2 đứng đầu ở cả ba đơn vị và cả bảy mức lịch sử.
- **Câu nối sang Quyền:** “Fine-tuning tự do đã là một đối chứng mạnh trong nhóm model được huấn luyện riêng. Giờ cần kiểm tra liệu thêm ràng buộc giữ trọng số gần source có cải thiện hơn nữa hay không.”

[Nguồn chính cho phần Đức Hùng — Cấu hình TPE v2](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/configs/coldstart/tuned-settings-v2.json) · [Code backbone và forecast head](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/ev_coldstart/model.py) · [Chương 4 mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2004%20-%20Methodology.tex) · [Bảng Final chính](https://github.com/HungLD9505/adaptive-retention-ev/tree/a167d94/report/AIP491-G10-thesis-fpt/Results)

### 3.4. Nguyễn Mạnh Quyền — Retention, RQ2–RQ3, Limitations và Conclusion

| Slide cũ | Thesis và nội dung slide cũ | Nội dung trình bày theo bản mới |
|---|---|---|
| 49, 53 — Latent retention | Hai encoder xử lý cùng input, phạt chênh lệch hidden state đã chuẩn hóa theo source. | **Thay bằng L2-SP trên trọng số backbone và head.** Dùng Hình 2.1 mới để giải thích M5 Frozen, M8 L2-SP và M7 Plain fine-tuning. |
| 54–57 — Controller | Hệ số ban đầu 0,1, ba nhánh mỗi block 14 ngày, so paired gains và bootstrap để quyết định đổi. | **Thay bằng hai slide:** chọn $\lambda$ trên Development và lịch M9 theo số ngày tích lũy. |
| 58–59, 62–63 — RQ3 fusion | Stable/Fast, static weight 0,430782, Fixed-share, follow-up 46 ID. | **Thay cụm slide bằng RQ3 theo trạm.** Giải thích log ratio M7/M3, bốn đặc trưng từ prefix, biểu đồ Spearman và phân bố negative transfer. |
| 60–61 — Metric và RQ2 | MAE cả ngày theo kWh, số nhóm thắng Fixed/Online-best. | Trình bày **relative MAE**, geometric mean, median paired effect, sign test và Holm. Dùng đường quét $\lambda$ cùng kết quả M7/M8/M9/M8′/M10. |
| 64 — Conclusion | Source initialization giảm MAE rõ, lợi ích switching/fusion còn bất định. | Chốt **Chronos-2 tốt nhất**, **plain fine-tuning mạnh trong nhóm model train riêng**, **retention nhẹ có ích ở một số cấu hình CHARGED**, lợi ích transfer thay đổi theo trạm. |

**Slide RQ2.1 — L2-SP và nguồn công thức**

$$
\mathcal L(\theta)
=\frac{1}{\lvert C\rvert}\sum_{(i,h)\in C}
\left|\widehat{\tilde y}_{i,h}(\theta)-\tilde y_{i,h}\right|
+\lambda\|\theta-\theta_{\mathrm{src}}\|_2^2 .
$$

- $C$ là tập giờ có nhãn hợp lệ trong batch. Thành phần đầu là masked MAE trên thang chuẩn hóa.
- Thành phần sau là L2-SP của **Li, Grandvalet và Davoine (ICML 2018)**. Paper dùng hệ số $\alpha/2$, còn Chương 4 viết $\lambda=\alpha/2$. Gradient của penalty là $2\lambda(\theta-\theta_{\mathrm{src}})$.
- **M7:** khởi tạo từ source, $\lambda=0$. **M8:** giữ $\lambda^*(k)$ suốt replay. **M5:** dùng source nguyên trạng. **M9:** cập nhật $\lambda$ theo số ngày. **M8′:** dùng bộ $\lambda$ từ dataset kia. **M10:** oracle hồi cứu để mô tả khoảng cách tới lựa chọn tốt nhất đã thử trên test.

**Slide RQ2.2 — Chọn hệ số và cập nhật M9**

1. Tìm hai biên bằng lũy thừa của 10. So với M7 và M5 qua khoảng 95% của median log ratio trên Development.
2. Quét lưới log với bốn bước mỗi bậc thập phân, ứng viên dạng $10^{j_{\mathrm{lo}}+i/4}$.
3. Áp dụng **one-standard-error** theo Hastie et al.: trong tập ứng viên cách điểm thấp nhất tối đa một standard error, chọn $\lambda$ lớn nhất. Lấy giá trị giữa của ba seed Development để khóa.
4. M9 nội suy $\log\lambda$ theo $\log(k+\tau)$ giữa bảy điểm đã chọn, với $\tau$ là số ngày đã replay. Khi vượt 56 ngày, giữ $\lambda^*(56)$.

| $k$ ngày | 1 | 2 | 4 | 7 | 14 | 28 | 56 |
|---|---:|---:|---:|---:|---:|---:|---:|
| UrbanEV $\lambda^*(k)$ | $10^2$ | $10^2$ | $10^3$ | $10^{2.25}$ | $10^1$ | $10^{-0.25}$ | $10^{-0.25}$ |
| CHARGED $\lambda^*(k)$ | $10^0$ | $10^{-0.5}$ | $10^{-0.5}$ | $10^{-0.5}$ | $10^{-0.5}$ | $10^{-0.75}$ | $10^{-0.25}$ |

- **Ví dụ để nói:** một trạm UrbanEV bắt đầu ở $k=7$. M8 giữ $10^{2.25}$. M9 đọc đường nội suy khi lịch sử tăng và đi đến $10^{-0.25}$ tại 28 ngày.
- **Giới hạn của selector:** biên dùng median ghép cặp, trong khi thứ hạng tuning dùng mean log relative error. Median ít đổi vẫn có thể đi cùng geometric mean xấu đi. Sau đó one-SE ưu tiên hệ số lớn, nên vùng penalty nhẹ có thể bị bỏ lỡ.

**Slide Results — Hai cách gộp error**

| Đại lượng | Cách tính | Dùng khi nói gì? |
|---|---|---|
| MAE kWh theo trạm | Trung bình sai số tuyệt đối trên giờ được chấm, rồi trung bình các seed có kết quả. | Sai số tuyệt đối và đầu vào để tính tỷ số. |
| Relative MAE và geometric mean | Chia MAE phương pháp cho MAE M1 tại cùng trạm, sau đó lấy $\exp(\mathrm{mean}(\log r_s))$ qua trạm. | Bảng xếp hạng. M1 bằng 1, dưới 1 nghĩa là tốt hơn M1. |
| Median paired effect | Với mỗi trạm lấy $\ell_s=\log(\mathrm{MAE}_{A,s}/\mathrm{MAE}_{B,s})$. Báo $100\,[\exp(\mathrm{median}(\ell_s))-1]\%$. | Hiệu ứng của A so B ở trạm điển hình. Số âm có lợi cho A. |
| Sign test và Holm | Sign test đếm dấu chênh lệch theo trạm. Khoảng 95% cho median dùng order statistics. Điều chỉnh Holm theo họ phép thử đã định. | Kiểm định chính. Wilcoxon là kết quả phụ theo analysis plan đã cập nhật. |

- **Tránh diễn giải nhầm:** median effect và geometric mean có thể cho thứ hạng khác ở một vài hàng, vì cách gộp khác nhau. Một $p$ nhỏ cũng có thể đi cùng chênh lệch thực tế rất nhỏ.
- **Mốc tham chiếu tại $k=14$:** UrbanEV M7 **0,692**, M11 **0,627**. CHARGED năm thành phố M7 **0,679**, M11 **0,551**. CHARGED-SZH M7 **0,733**, M11 **0,614**. Đây là geometric-mean relative errors.

**Slide RQ2.3 — Kết quả và ablation**

| So sánh | Kết quả cần nói |
|---|---|
| M8 so M7 trên UrbanEV | M8 cao hơn **0,5–2,5%** tại trạm điển hình. Hệ số đã chọn ở lịch sử ngắn/mức vừa kéo mô hình gần frozen. |
| M8 so M7 trên CHARGED năm thành phố | Ở $k\le7$ chưa thấy khác biệt có ý nghĩa. Ở $k\ge14$, M8 cao hơn **1,4–3,0%**. Quét hồi cứu cho thấy vùng khoảng $\lambda=0,1$ có thể cho lợi ích nhỏ khi lịch sử ngắn. |
| M8 so M7 trên CHARGED-SZH | M8 giảm **1,6–3,8%** theo median effect từ 2 đến 28 ngày. Đây là nhóm có lợi ích rõ nhất với cấu hình L2-SP đã chọn. |
| M9 so M8 | UrbanEV giảm **1,2–2,7%** ở $k\le14$ khi M9 nới penalty. M9 vẫn đứng sau M7 trên UrbanEV. CHARGED năm thành phố chỉ có lợi so với M8 ở $k=1$. |
| M8′ và M10 | Hệ số UrbanEV mang sang CHARGED làm tăng lỗi **6,0–19,1%** ở $k\le14$ so với dùng bộ CHARGED. M10 nhìn lại các ứng viên trên test, thuộc phân tích mô tả. |

**Slide RQ3 — Trạm nào hưởng lợi?**

- **Transfer gain:** $\ell^{\mathrm{TL}}_s=\log(\mathrm{MAE}_{\mathrm{M7},s}/\mathrm{MAE}_{\mathrm{M3},s})$.
- **Retention gain:** $\ell^{\mathrm{RT}}_s=\log(\mathrm{MAE}_{\mathrm{M8},s}/\mathrm{MAE}_{\mathrm{M7},s})$.
- **Bốn đặc trưng lấy từ prefix:** mean kWh, $\mathrm{CV}=\sigma/\mu$, tỷ lệ giờ hợp lệ có kWh bằng 0, và độ giống profile ngày của trạm với profile Source cùng thành phố. Chúng phục vụ phân tích RQ3.
- **Cách đọc Spearman:** log ratio càng âm thì phương pháp đầu càng có lợi. Tương quan âm nghĩa là đặc trưng cao hơn đi cùng lợi ích lớn hơn.
- **Ví dụ $k=7$:** mean, CV và tỷ lệ giờ 0 có Spearman **−0,17 / +0,27 / +0,21** trên UrbanEV và **−0,20 / +0,61 / +0,63** trên CHARGED năm thành phố.
- **Kết luận RQ3:** trạm bận và đều đặn thường hưởng lợi hơn. Profile similarity đổi dấu giữa hai dataset. Có **5,6–19,7%** trạm lỗi tăng với transfer tùy $k$ và nhóm. Đây là liên hệ thống kê, chưa kiểm định thành chính sách chọn mô hình cho trạm mới.

**Slide Conclusion, Limitations và Future Work**

- **RQ1:** fine-tuning source cùng thành phố giúp so với target-only. Chronos-2 zero-shot có điểm thấp nhất trên tất cả nhóm và $k$ đã thử.
- **RQ2:** penalty mạnh thiếu lợi ích. Có lợi ích nhỏ với penalty yếu trong một số thiết lập CHARGED. Tác động của M9 phụ thuộc mức penalty của M8 và hình dạng đường Development.
- **RQ3:** hiệu quả transfer khác nhau giữa các trạm. Trạm bận, đều đặn trên UrbanEV và CHARGED năm thành phố thường có lợi hơn. Kết quả chưa cho quy tắc dùng chung theo profile thành phố.
- **Giới hạn cần nói:** cold start mô phỏng, dữ liệu upstream đã xử lý, các trạm cùng thành phố có thể phụ thuộc lẫn nhau, JHB chỉ có hai trạm test và SPO có năm. UrbanEV $k=56$ dùng bốn seed vì lỗi số của M3. M8′ trên UrbanEV dùng hệ số CHARGED từ hai seed Development tại thời điểm khóa. Một CHARGED run dùng L4 thay cho T4.
- **Future work:** theo dõi từ ngày mở cửa thật, thử selector $\lambda$ ưu tiên penalty yếu hoặc objective gộp khác trên Development, kiểm định chính sách chọn transfer từ đặc trưng prefix trên cohort mới, và so Chronos-2 fine-tuned với zero-shot trong cùng replay.

[Nguồn chính cho phần Quyền — Analysis plan](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/docs/data/COLDSTART_ANALYSIS_PLAN.md) · [Chương 5](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2005%20-%20Result%20analysis.tex) · [Chương 6](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2006%20-%20Conclusion.tex)

## 4. Tra nguồn công thức và số liệu khi làm slide

| Nội dung | Tác giả hoặc nguồn gốc | Link GitHub để dẫn |
|---|---|---|
| UrbanEV và CHARGED | Han Li et al. (2025), Guo et al. (2025). Quy tắc gộp, lọc và cohort là của thesis. | [Chương 3](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2003%20-%20Data%20processing.tex) |
| GRU, DLinear và head 24 đầu ra | Cho et al. (2014), Zeng et al. (2023). Head, kích thước và clipping được ghi trong Chương 4. | [Chương 2](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2002%20-%20Theoretical%20Background.tex) · [Code triển khai](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/ev_coldstart/model.py) |
| Mean absolute scaling, Chronos-2 | Ansari et al. (2024) cho scale Chronos, Ansari et al. (2025) cho Chronos-2. | [Danh mục BibTeX](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/references.bib) · [Code dữ liệu](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/ev_coldstart/data.py) |
| Adam, TPE, Optuna | Kingma & Ba (2015), Bergstra et al. (2011), Akiba et al. (2019). Điểm chọn backbone và số bước lấy từ output tuning. | [Tuning v2](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/configs/coldstart/tuned-settings-v2.json) |
| L2-SP và lịch $\lambda$ | Li et al. (2018) cho penalty, Press et al. (2007) cho ý tưởng bracketing, Hastie et al. (2009) cho one-SE. Lịch M9 là đặc tả của nhóm. | [Chương 4](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Chapter%2004%20-%20Methodology.tex) · [Hình L2-SP mới](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Figures/fig-retention.tex) |
| Relative MAE, geometric mean, sign test, Holm, Spearman | Hyndman & Koehler, Davydenko & Fildes, Hollander et al., Holm, Spearman. | [Analysis plan](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/docs/data/COLDSTART_ANALYSIS_PLAN.md) · [Mã metric](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/ev_coldstart/evaluate.py) |
| Phạm vi và thiết lập Final | UrbanEV chạy với bản cấu hình khóa v2. CHARGED dùng bản v1. Tên **release** chứa v1 ở cả hai dataset. | [UrbanEV lock v2](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/configs/coldstart/e2e-final-urbanev-v2.json) · [CHARGED lock v1](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/configs/coldstart/e2e-final-charged-v1.json) |
| Đối chiếu chi tiết, khoảng và phụ lục | Bảng kết quả sinh từ Final. Phụ lục A có effect, khoảng, $p$ đã hiệu chỉnh và MDE. Phụ lục B giải thích các hằng số cố định. | [Phụ lục A](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Appendix%20A%20-%20Detailed%20Results.tex) · [Phụ lục B](https://github.com/HungLD9505/adaptive-retention-ev/blob/a167d94/report/AIP491-G10-thesis-fpt/Chapters/Appendix%20B%20-%20Fixed%20Constants.tex) |

## 5. Chốt nội dung slide trước khi gửi báo cáo

- [ ] **Đức:** mở đúng bài toán 24→24, liệt kê bảy mức $k$, đổi cả ba RQ trên slide và dùng gap của #139.
- [ ] **Mạnh Hùng:** thay bảng cohort, P95, tensor và quy tắc chấm. Giải thích vì sao M3 bắt đầu ở $k=2$, và vì sao CHARGED-SZH báo riêng.
- [ ] **Đức Hùng:** đưa bảng điểm TPE lên slide chọn model. Trình bày cả DLinear và GRU. Thay số 29,80–33,35% bằng kết quả RQ1 mới, có Chronos-2 và nhãn đúng metric.
- [ ] **Quyền:** thay toàn bộ cụm latent retention, confidence switch và fusion bằng L2-SP, M9, RQ2 và RQ3 mới. Dùng sign test + Holm khi trình bày thống kê chính.
- [ ] **Cả nhóm:** ở mỗi bảng kết quả phải có dataset, đối chứng và metric. Phân biệt geometric-mean relative error với hiệu ứng median theo trạm, đặc biệt khi hai số có thứ hạng hơi khác.
- [ ] **Cả nhóm:** khi ghi nguồn dưới slide, dùng revision GitHub cố định. Kết quả cũ chỉ dùng trong slide đối chiếu lịch sử. Kết quả Final mới lấy từ hai release và bảng LaTeX mới.

**Mạch nói chung**

- **Đức:** Đặt câu hỏi trạm có ít lịch sử nên dùng phương pháp dự báo nào.
- **Mạnh Hùng:** Xác định dữ liệu có thể dùng lúc phát và những giờ được chấm chung.
- **Đức Hùng:** Giải thích vì sao chọn DLinear và GRU, rồi trình bày kết quả so với các baseline, gồm Chronos-2.
- **Quyền:** Trình bày khi nào L2-SP có ích, trạm nào hưởng lợi, và kết luận áp dụng được trong phạm vi nào.

**Đối chiếu khi soạn:** Các mốc slide được đọc từ deck gốc. 123 ô số trong hai bảng kết quả chính của thesis FPT đã được đối chiếu với các CSV tổng hợp từ hai release Final và đều khớp ở ba chữ số thập phân. Đây là rà soát tài liệu và kết quả đã công bố. Việc huấn luyện và kiểm định từ dữ liệu gốc chưa được chạy lại trong lần soạn báo cáo này.
