-- Replica of the old Django schema (column types from the real database),
-- used to test scripts/migrate_from_django.py and drop_django_tables.py.
CREATE TABLE django_migrations (id bigserial PRIMARY KEY, app varchar(255) NOT NULL, name varchar(255) NOT NULL, applied timestamptz NOT NULL DEFAULT now());
CREATE TABLE django_content_type (id serial PRIMARY KEY, app_label varchar(100) NOT NULL, model varchar(100) NOT NULL);
CREATE TABLE auth_group (id serial PRIMARY KEY, name varchar(150) NOT NULL UNIQUE);
CREATE TABLE auth_permission (id serial PRIMARY KEY, name varchar(255) NOT NULL, content_type_id int NOT NULL REFERENCES django_content_type(id), codename varchar(100) NOT NULL);
CREATE TABLE auth_group_permissions (id bigserial PRIMARY KEY, group_id int NOT NULL REFERENCES auth_group(id), permission_id int NOT NULL REFERENCES auth_permission(id));
CREATE TABLE core_user (
    id bigserial PRIMARY KEY,
    password varchar(128) NOT NULL,
    last_login timestamptz NULL,
    is_superuser boolean NOT NULL,
    username varchar(150) NOT NULL UNIQUE,
    first_name varchar(150) NOT NULL,
    last_name varchar(150) NOT NULL,
    is_staff boolean NOT NULL,
    is_active boolean NOT NULL,
    date_joined timestamptz NOT NULL,
    email varchar(254) NOT NULL UNIQUE
);
CREATE TABLE core_user_groups (id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES core_user(id), group_id int NOT NULL REFERENCES auth_group(id));
CREATE TABLE core_user_user_permissions (id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES core_user(id), permission_id int NOT NULL REFERENCES auth_permission(id));
CREATE TABLE django_admin_log (id serial PRIMARY KEY, action_time timestamptz NOT NULL, object_id text, object_repr varchar(200) NOT NULL, action_flag smallint NOT NULL, change_message text NOT NULL, content_type_id int REFERENCES django_content_type(id), user_id bigint NOT NULL REFERENCES core_user(id));
CREATE TABLE django_session (session_key varchar(40) PRIMARY KEY, session_data text NOT NULL, expire_date timestamptz NOT NULL);
CREATE TABLE home_profile (
    id bigserial PRIMARY KEY,
    title varchar(255) NOT NULL,
    image varchar(100) NOT NULL,
    description text NULL,
    phone varchar(20) NOT NULL,
    location varchar(255) NOT NULL,
    facebook_url varchar(200) NOT NULL,
    github_url varchar(200) NOT NULL,
    instagram_url varchar(200) NOT NULL,
    linkedin_url varchar(200) NOT NULL,
    cv varchar(100) NOT NULL,
    game_url varchar(200) NOT NULL,
    user_id bigint NOT NULL UNIQUE REFERENCES core_user(id)
);
CREATE TABLE home_skillcategory (id bigserial PRIMARY KEY, title varchar(255) NOT NULL);
CREATE TABLE home_skill (id bigserial PRIMARY KEY, name varchar(255) NOT NULL, category_id bigint NOT NULL REFERENCES home_skillcategory(id));
CREATE TABLE home_experience (id bigserial PRIMARY KEY, title varchar(255) NOT NULL, company varchar(255) NOT NULL, start_date date NOT NULL, end_date date NULL, location varchar(255) NOT NULL, tasks jsonb NOT NULL);
CREATE TABLE home_project (id bigserial PRIMARY KEY, title varchar(255) NOT NULL, description text NOT NULL, image varchar(100) NOT NULL, source_link varchar(200) NOT NULL, demo_link varchar(200) NULL);
CREATE TABLE home_reward (id bigserial PRIMARY KEY, title varchar(255) NOT NULL, description text NOT NULL, image varchar(100) NOT NULL, link varchar(200) NOT NULL, date_earned date NULL);
-- Leftovers from django-silk / django-sql-explorer found in the real database
CREATE TABLE silk_request (id varchar(36) PRIMARY KEY, path varchar(190) NOT NULL);
CREATE TABLE silk_response (id varchar(36) PRIMARY KEY, request_id varchar(36) NOT NULL UNIQUE REFERENCES silk_request(id));
CREATE TABLE explorer_query (id serial PRIMARY KEY, title varchar(255) NOT NULL, created_by_user_id bigint NULL REFERENCES core_user(id));

INSERT INTO django_migrations (app, name) VALUES
    ('core', '0001_initial'), ('home', '0001_initial'), ('home', '0002_skillcategory_skill'),
    ('home', '0003_experience'), ('home', '0004_project'), ('home', '0005_reward'),
    ('home', '0006_alter_experience_options_alter_reward_options_and_more');
