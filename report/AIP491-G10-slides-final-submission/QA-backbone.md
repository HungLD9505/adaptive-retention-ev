# Ghi chú bảo vệ · Chọn backbone

Dùng khi hội đồng hỏi về vòng benchmark trước. Ghi chú này nằm riêng ngoài deck.

**Vì sao đưa GRU vào danh sách ứng viên?** Benchmark sơ bộ thử nhiều họ phương pháp, gồm mô hình thống kê, học máy và mạng nơ-ron. Hai triển khai A/B dùng cùng bốn trạm UrbanEV với 14 ngày lịch sử ban đầu. Trong chế độ transfer, MAE của GRU và LSTM lần lượt là 5,3150 và 5,3356 kWh ở A, 5,3157 và 5,3168 kWh ở B. GRU cho kết quả cạnh tranh trong thiết lập đó. Chênh lệch với LSTM nhỏ, và thứ hạng chỉ áp dụng trong từng triển khai.

**Vì sao chốt DLinear và GRU?** Vòng chọn cho thí nghiệm chính dùng cùng ngân sách để tune DLinear, GRU và LSTM trên Development, riêng cho từng dataset. Tiêu chí là điểm fine-tuning M7, tức trung bình log MAE tương đối so với daily naive. Trên UrbanEV, DLinear có điểm thấp nhất, −0,3892. Trên CHARGED, GRU có điểm thấp nhất, −0,2998. Đây là căn cứ trực tiếp để chốt hai backbone.

> Khảo sát trước cho thấy GRU cạnh tranh khi chuyển giao, nên đây là một ứng viên đáng thử. Trong thí nghiệm chính, nhóm chốt backbone riêng cho từng bộ dữ liệu theo cùng tiêu chí trên Development. DLinear dẫn sát trên UrbanEV và GRU có điểm thấp nhất trên CHARGED.

Nguồn đối chiếu

- Thesis cũ, §5.2.1 và Table 5.2, trong report/AIP491-G10-thesis/PR133-main-8156031.txt.
- Thesis bản nộp, §4.2 và Phụ lục B, trong docs/review-github-2026-12-13/PR158-thesis-nop.pdf.
