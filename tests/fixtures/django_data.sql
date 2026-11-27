-- Sample rows shaped like the real data (ids deliberately non-contiguous).
INSERT INTO core_user (id, password, last_login, is_superuser, username, first_name, last_name, is_staff, is_active, date_joined, email) VALUES
    (1, 'pbkdf2_sha256$870000$abcdefghijklmnop$ZmFrZWhhc2g=', '2026-05-01 10:00:00+00', true, 'ahmedatef123456', 'Ahmed', 'Atef', true, true, '2025-11-22 09:40:00+00', 'ahmed@example.com'),
    (2, 'pbkdf2_sha256$870000$qrstuvwxyzabcdef$b3RoZXJoYXNo', NULL, false, 'viewer654321', 'View', 'Only', false, true, '2025-12-01 12:00:00+00', 'viewer@example.com'),
    (5, 'pbkdf2_sha256$870000$staffstaffstaff1$c3RhZmZoYXNo', NULL, false, 'staff111111', 'Staff', 'Member', true, false, '2026-01-01 12:00:00+00', 'staff@example.com');
INSERT INTO home_profile (id, title, image, description, phone, location, facebook_url, github_url, instagram_url, linkedin_url, cv, game_url, user_id) VALUES
    (1, 'Backend Developer', 'media/profile/images/profile-image_xeny7d', 'Builds APIs & things <safely>.', '+20 100 000 0000', 'Cairo, Egypt',
     'https://facebook.com/x', 'https://github.com/x', 'https://instagram.com/x', 'https://linkedin.com/in/x',
     'media/cv_files/resume-backend-24-3-2026_d4vvb1.pdf', 'https://x.itch.io/', 1);
INSERT INTO home_skillcategory (id, title) VALUES (1, 'Languages'), (3, 'Frameworks');
INSERT INTO home_skill (id, name, category_id) VALUES (1, 'Python', 1), (2, 'Go', 1), (7, 'Django', 3), (9, 'FastAPI', 3);
INSERT INTO home_experience (id, title, company, start_date, end_date, location, tasks) VALUES
    (1, 'Backend Engineer', 'Tech Corp', '2023-01-01', NULL, 'Remote', '["Designed services.", "Cut latency by 40%."]'),
    (4, 'Intern', 'Startup', '2022-06-01', '2022-12-31', 'Cairo', '[]');
INSERT INTO home_project (id, title, description, image, source_link, demo_link) VALUES
    (3, 'Alpha', 'Microservice backend.', 'media/project/images/cover_bn9icn', 'https://github.com/x/alpha', 'https://alpha.example.com'),
    (12, 'Beta', 'CLI tool.', 'project/images/no_prefix_abc123', 'https://github.com/x/beta', NULL);
INSERT INTO home_reward (id, title, description, image, link, date_earned) VALUES
    (1, 'AWS Certified', 'Cloud.', 'media/reward/images/image_2025-12-01_165853114_ttxvu9', 'https://aws.example.com/verify/1', '2025-12-01'),
    (10, 'Hackathon', 'Won.', 'media/reward/images/image_2026-02-08_003024758_cpya3b', 'https://hack.example.com', NULL);
SELECT setval('core_user_id_seq', 5), setval('home_profile_id_seq', 1), setval('home_skillcategory_id_seq', 3),
       setval('home_skill_id_seq', 9), setval('home_experience_id_seq', 4), setval('home_project_id_seq', 12),
       setval('home_reward_id_seq', 10);
INSERT INTO django_session VALUES ('abc', 'data', now());
INSERT INTO silk_request VALUES ('r1', '/api/');
INSERT INTO silk_response VALUES ('s1', 'r1');
