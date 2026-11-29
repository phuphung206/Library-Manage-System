-- =====================================================================
-- SAMPLE DATA for the Library Management System (Group 12)
-- Run AFTER Database/schema.sql. The script deletes existing data and reloads it,
-- so it can be run any number of times.
--
-- Password of ALL sample accounts: 123456
--   admin     : phu.admin@lms.example.com / LIB-2026-001
--   librarian : minh.lib@lms.example.com  / LIB-2026-002
--   member    : phuphung206@gmail.com     / MEM-2026-007  (demo account with a real mailbox)
--   member    : sofia@example.com         / MEM-2026-001 ...
--
-- Sample members use example.com addresses (reserved, never delivered) so no e-mail
-- is ever sent to strangers. Only phuphung206@gmail.com receives real e-mails.
-- =====================================================================
USE library_management_system;
GO

SET NOCOUNT ON;

-- 1. Delete existing data (system_configs is kept)
DELETE FROM notifications;
DELETE FROM fine_payments;
DELETE FROM fines;
DELETE FROM reservations;
DELETE FROM loan_transactions;
DELETE FROM book_copies;
DELETE FROM book_authors;
DELETE FROM book_titles;
DELETE FROM authors;
DELETE FROM publishers;
DELETE FROM categories;
UPDATE system_configs SET updated_by = NULL;
DELETE FROM users;
GO

DECLARE @pwd VARCHAR(255) = '$2b$12$uCsaHSTW9NbjqYt6UZ3LKuStAmqRiRXRKF1C7Mb.a083qWpAeosrK'; -- "123456"
DECLARE @now DATETIME2 = SYSDATETIME();
DECLARE @expiry DATE = DATEADD(YEAR, 1, CAST(@now AS DATE));

-- 2. Users: 1 admin, 1 librarian, 6 members
--    #5 is LOCKED, #8 has an expired card, #7 has unpaid fines (see section 7)
SET IDENTITY_INSERT users ON;
INSERT INTO users (user_id, card_number, full_name, email, password_hash, phone, identity_number, address, role, status, membership_expiry_date) VALUES
(1, 'LIB-2026-001', N'Phùng Gia Phú',     'phu.admin@lms.example.com', @pwd, '0901234567', '079012345678', N'Binh Thanh, HCMC', 'ADMIN',     'ACTIVE', NULL),
(2, 'LIB-2026-002', N'Trần Tuấn Minh',    'minh.lib@lms.example.com',  @pwd, '0912345678', '079012345679', N'District 1, HCMC',     'LIBRARIAN', 'ACTIVE', NULL),
(3, 'MEM-2026-001', N'Sofia Perez',       'sofia@example.com',       @pwd, '0923456789', '079012345680', N'District 2, HCMC',     'MEMBER',    'ACTIVE', @expiry),
(4, 'MEM-2026-002', N'Alex Morgan',       'alex@example.com',        @pwd, '0934567890', '079012345681', N'District 7, HCMC',     'MEMBER',    'ACTIVE', @expiry),
(5, 'MEM-2026-003', N'Jamie Chen',        'jamie@example.com',       @pwd, '0945678901', '079012345682', N'Go Vap, HCMC',     'MEMBER',    'LOCKED', @expiry),
(6, 'MEM-2026-004', N'Nguyễn Việt Hoàng', 'hoang@example.com',       @pwd, '0956789012', '079012345683', N'District 3, HCMC',     'MEMBER',    'ACTIVE', @expiry),
(7, 'MEM-2026-005', N'Lê Thị Mai',        'mai.le@example.com',      @pwd, '0967890123', '079012345684', N'District 5, HCMC',     'MEMBER',    'ACTIVE', @expiry),
(8, 'MEM-2026-006', N'Trần Quốc Tuấn',    'tuan.tran@example.com',   @pwd, '0978901234', '079012345685', N'District 10, HCMC',    'MEMBER',    'ACTIVE', DATEADD(DAY, -10, CAST(@now AS DATE))),
-- Demo account (real mailbox): has a loan due in 2 days and is first in the queue for "How to Win Friends"
(9, 'MEM-2026-007', N'Phùng Gia Phú',     'phuphung206@gmail.com',   @pwd, '0909206206', '079012345686', N'Binh Thanh, HCMC',     'MEMBER',    'ACTIVE', @expiry);
SET IDENTITY_INSERT users OFF;

-- 3. Categories, publishers, authors
SET IDENTITY_INSERT categories ON;
INSERT INTO categories (category_id, category_name, description) VALUES
(1, N'Computer Science',       N'Programming, algorithms, AI, data'),
(2, N'Psychology',             N'Behavioural science, thinking, the brain'),
(3, N'Economics & Management',  N'Business, finance, people management'),
(4, N'Science Fiction',        N'Sci-fi and fantasy adventures'),
(5, N'Vietnamese Literature',  N'Short stories and contemporary novels'),
(6, N'History & Science',      N'Human history, cosmology'),
(7, N'Self-help',              N'Personal development, communication');
SET IDENTITY_INSERT categories OFF;

SET IDENTITY_INSERT publishers ON;
INSERT INTO publishers (publisher_id, publisher_name) VALUES
(1, N'MIT Press'), (2, N'Farrar, Straus and Giroux'), (3, N'Addison-Wesley'), (4, N'Chilton Books'),
(5, N'Prentice Hall'), (6, N'Tre Publishing House'), (7, N'Simon & Schuster'), (8, N'Harper');
SET IDENTITY_INSERT publishers OFF;

SET IDENTITY_INSERT authors ON;
INSERT INTO authors (author_id, author_name, biography) VALUES
(1, N'Thomas H. Cormen',  N'Computer science professor.'),
(2, N'Daniel Kahneman',   N'Psychologist, Nobel laureate in Economics.'),
(3, N'David Thomas',      N'Author of software engineering books.'),
(4, N'Frank Herbert',     N'American novelist, author of Dune.'),
(5, N'Robert C. Martin',  N'Author of Clean Code (Uncle Bob).'),
(6, N'Nguyễn Nhật Ánh',   N'Vietnamese novelist known for stories about childhood.'),
(7, N'Dale Carnegie',     N'Author of How to Win Friends and Influence People.'),
(8, N'Yuval Noah Harari', N'History professor, author of Sapiens.');
SET IDENTITY_INSERT authors OFF;

-- 4. Book titles
SET IDENTITY_INSERT book_titles ON;
INSERT INTO book_titles (book_id, isbn, title, category_id, publisher_id, publication_year, summary, cover_price) VALUES
(1, '9780262033848', N'Introduction to Algorithms',          1, 1, 2009, N'The classic textbook on algorithms.', 450000),
(2, '9780374533557', N'Thinking, Fast and Slow',             2, 2, 2011, N'An analysis of the two systems of thinking.',           220000),
(3, '9780201616224', N'The Pragmatic Programmer',            1, 3, 1999, N'A practical handbook for software developers.',            300000),
(4, '9780441013593', N'Dune',                                4, 4, 1965, N'A science-fiction masterpiece.',             250000),
(5, '9780132350884', N'Clean Code',                          1, 5, 2008, N'How to write clean, maintainable code.',      120000),
(6, '9786041000001', N'Dreamy Eyes',                         5, 6, 1990, N'A novel about first love in school years.',       90000),
(7, '9786041000002', N'Ticket to Childhood',                 5, 6, 2008, N'Memories of childhood.',                           80000),
(8, '9780671027032', N'How to Win Friends and Influence People',                        7, 7, 1936, N'The art of dealing with people.',            86000),
(9, '9780062316097', N'Sapiens: A Brief History of Humankind',         6, 8, 2011, N'The story of human evolution.',        200000);
SET IDENTITY_INSERT book_titles OFF;

INSERT INTO book_authors (book_id, author_id) VALUES
(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 6), (7, 6), (8, 7), (9, 8);

-- 5. Physical copies (statuses match the loans and reservations below)
SET IDENTITY_INSERT book_copies ON;
INSERT INTO book_copies (copy_id, book_id, barcode, zone, shelf, floor, status) VALUES
(1,  1, 'M-0382', N'A', N'A1', N'1', 'BORROWED'),  (2,  1, 'M-0383', N'A', N'A1', N'1', 'AVAILABLE'),
(3,  2, 'M-0431', N'B', N'B2', N'1', 'BORROWED'),  (4,  2, 'M-0432', N'B', N'B2', N'1', 'BORROWED'),
(5,  3, 'M-0894', N'A', N'A2', N'1', 'BORROWED'),  (6,  3, 'M-0895', N'A', N'A2', N'1', 'AVAILABLE'),
(7,  4, 'M-0954', N'C', N'C1', N'2', 'BORROWED'),  (8,  4, 'M-0955', N'C', N'C1', N'2', 'BORROWED'),
(9,  5, 'M-1101', N'A', N'A3', N'1', 'RESERVED'),  (10, 5, 'M-1102', N'A', N'A3', N'1', 'BORROWED'),
(11, 6, 'M-1201', N'D', N'D1', N'2', 'AVAILABLE'), (12, 6, 'M-1202', N'D', N'D1', N'2', 'AVAILABLE'),
(13, 7, 'M-1301', N'D', N'D2', N'2', 'DAMAGED'),   (14, 7, 'M-1302', N'D', N'D2', N'2', 'AVAILABLE'),
(15, 8, 'M-1401', N'E', N'E1', N'3', 'BORROWED'),  (16, 8, 'M-1402', N'E', N'E1', N'3', 'BORROWED'),
(17, 9, 'M-1501', N'E', N'E2', N'3', 'AVAILABLE'), (18, 9, 'M-1502', N'E', N'E2', N'3', 'LOST');
SET IDENTITY_INSERT book_copies OFF;

-- 6. Loans (8 active: 2 overdue and 1 due today; 2 returned)
SET IDENTITY_INSERT loan_transactions ON;
INSERT INTO loan_transactions (loan_id, copy_id, member_id, checkout_librarian_id, checkin_librarian_id, borrow_date, due_date, return_date, renewal_count, return_condition, status) VALUES
(1,  1,  3, 2, NULL, DATEADD(DAY, -3,  @now), DATEADD(DAY, 11,  @now), NULL, 0, NULL, 'BORROWED'),
(2,  3,  4, 2, NULL, DATEADD(DAY, -20, @now), DATEADD(DAY, -6,  @now), NULL, 0, NULL, 'OVERDUE'),
(3,  5,  6, 1, NULL, DATEADD(DAY, -5,  @now), DATEADD(DAY, 9,   @now), NULL, 0, NULL, 'BORROWED'),
(4,  7,  3, 2, NULL, DATEADD(DAY, -24, @now), DATEADD(DAY, 4,   @now), NULL, 1, NULL, 'BORROWED'),
(5,  8,  4, 2, NULL, DATEADD(DAY, -2,  @now), DATEADD(DAY, 12,  @now), NULL, 0, NULL, 'BORROWED'),
(6,  15, 3, 2, NULL, DATEADD(DAY, -18, @now), DATEADD(DAY, -4,  @now), NULL, 0, NULL, 'OVERDUE'),
(7,  16, 6, 1, NULL, DATEADD(DAY, -14, @now), DATEADD(HOUR, 6,  @now), NULL, 0, NULL, 'BORROWED'),
(8,  10, 7, 2, NULL, DATEADD(DAY, -1,  @now), DATEADD(DAY, 13,  @now), NULL, 0, NULL, 'BORROWED'),
(9,  12, 6, 2, 2,    DATEADD(DAY, -30, @now), DATEADD(DAY, -16, @now), DATEADD(DAY, -10, @now), 0, 'GOOD',    'RETURNED'),
(10, 13, 7, 2, 2,    DATEADD(DAY, -25, @now), DATEADD(DAY, -11, @now), DATEADD(DAY, -5,  @now), 0, 'DAMAGED', 'RETURNED'),
-- Phùng Gia Phú: one loan due in 2 days (triggers a due-reminder e-mail) and one returned on time (history)
(11, 4,  9, 2, NULL, DATEADD(DAY, -12, @now), DATEADD(HOUR, 47, @now), NULL, 0, NULL, 'BORROWED'),
(12, 17, 9, 2, 2,    DATEADD(DAY, -40, @now), DATEADD(DAY, -26, @now), DATEADD(DAY, -28, @now), 0, 'GOOD',    'RETURNED');
SET IDENTITY_INSERT loan_transactions OFF;

-- 7. Fines: #1 paid; #2 and #3 of Le Thi Mai unpaid (she is blocked from borrowing)
SET IDENTITY_INSERT fines ON;
INSERT INTO fines (fine_id, loan_id, member_id, fine_type, overdue_days, amount, status, created_at) VALUES
(1, 9,  6, 'OVERDUE', 6, 30000, 'PAID',   DATEADD(DAY, -10, @now)),
(2, 10, 7, 'OVERDUE', 6, 30000, 'UNPAID', DATEADD(DAY, -5,  @now)),
(3, 10, 7, 'DAMAGED', 0, 40000, 'UNPAID', DATEADD(DAY, -5,  @now));
SET IDENTITY_INSERT fines OFF;

INSERT INTO fine_payments (fine_id, librarian_id, payment_method, amount_paid, receipt_code, payment_date) VALUES
(1, 2, 'CASH', 30000, 'RCP-SEED-000001', DATEADD(DAY, -10, @now));

-- 8. FIFO reservation queue
--    Dune (both copies on loan): Hoang is first, Mai second
--    How to Win Friends (both copies on loan): Phùng Gia Phú is first, Alex second
--    Clean Code: copy M-1101 is held for Alex (READY_FOR_PICKUP)
SET IDENTITY_INSERT reservations ON;
INSERT INTO reservations (reservation_id, book_id, member_id, assigned_copy_id, reservation_date, hold_until, status) VALUES
(1, 4, 6, NULL, DATEADD(DAY, -2, @now), NULL, 'WAITING'),
(2, 4, 7, NULL, DATEADD(DAY, -1, @now), NULL, 'WAITING'),
(3, 8, 4, NULL, DATEADD(DAY, -1, @now), NULL, 'WAITING'),
(4, 5, 4, 9,    DATEADD(DAY, -3, @now), DATEADD(HOUR, 30, @now), 'READY_FOR_PICKUP'),
(5, 8, 9, NULL, DATEADD(DAY, -2, @now), NULL, 'WAITING');
SET IDENTITY_INSERT reservations OFF;

-- email_sent = 1: sample notifications must not trigger real e-mails
INSERT INTO notifications (user_id, notification_type, title, message, email_sent) VALUES
(4, 'RESERVATION_READY', N'Reservation Ready for Pickup: "Clean Code"', N'Dear Alex Morgan, a copy of the book you reserved is held for you at the circulation desk for 48 hours (barcode M-1101).', 1);
GO

PRINT N'Sample data loaded successfully.';
GO
