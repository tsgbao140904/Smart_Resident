-- ============================================================================
-- Smart Residence - PostgreSQL 17+ Complete Schema & Initial Seed Data
-- ============================================================================
-- Schema version : Alembic head (0003_optimize_indexes)
-- Contents       : 30 business tables + 1 alembic_version table (31 total),
--                  58 foreign keys, 10 unique constraints, 4 check constraints,
--                  all B-Tree / GIN trigram indexes, and clean initial demo data.
-- Compatibility  : psql, pgAdmin 4, DBeaver, DataGrip, Docker initdb.
--
-- Quick import (psql):
--   createdb -U postgres smart_residence
--   psql -U postgres -d smart_residence -v ON_ERROR_STOP=1 -f database/smart_residence.sql
-- ============================================================================

--
-- PostgreSQL database dump
--


-- Dumped from database version 17.12
-- Dumped by pg_dump version 17.12

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS public;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: apartments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.apartments (
    id integer NOT NULL,
    building_id integer NOT NULL,
    floor_id integer NOT NULL,
    code character varying(40) NOT NULL,
    area_sqm double precision NOT NULL,
    bedrooms integer NOT NULL,
    occupancy_status character varying(30) NOT NULL,
    owner_name character varying(140),
    tenant_name character varying(140),
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_apartments_area_pos CHECK ((area_sqm > (0)::double precision))
);


--
-- Name: apartments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.apartments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: apartments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.apartments_id_seq OWNED BY public.apartments.id;


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    id integer NOT NULL,
    actor_user_id integer,
    actor_role character varying(40),
    action character varying(80) NOT NULL,
    entity_type character varying(60) NOT NULL,
    entity_id character varying(60),
    reason text,
    details json,
    ip_address character varying(60),
    created_at timestamp with time zone NOT NULL
);


--
-- Name: audit_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_logs_id_seq OWNED BY public.audit_logs.id;


--
-- Name: buildings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.buildings (
    id integer NOT NULL,
    code character varying(30) NOT NULL,
    name character varying(140) NOT NULL,
    address character varying(255) NOT NULL,
    total_floors integer NOT NULL,
    description text,
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_buildings_total_floors_pos CHECK ((total_floors >= 1))
);


--
-- Name: buildings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.buildings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: buildings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.buildings_id_seq OWNED BY public.buildings.id;


--
-- Name: departments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.departments (
    id integer NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(140) NOT NULL,
    ai_label character varying(50),
    hotline character varying(40),
    description text,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: departments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.departments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: departments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.departments_id_seq OWNED BY public.departments.id;


--
-- Name: employees; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.employees (
    id integer NOT NULL,
    user_id integer NOT NULL,
    employee_code character varying(40) NOT NULL,
    department_id integer NOT NULL,
    job_title character varying(120) NOT NULL,
    is_available boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: employees_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.employees_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: employees_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.employees_id_seq OWNED BY public.employees.id;


--
-- Name: floors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.floors (
    id integer NOT NULL,
    building_id integer NOT NULL,
    floor_number integer NOT NULL,
    label character varying(60) NOT NULL
);


--
-- Name: floors_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.floors_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: floors_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.floors_id_seq OWNED BY public.floors.id;


--
-- Name: household_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.household_members (
    id integer NOT NULL,
    apartment_id integer NOT NULL,
    full_name character varying(140) NOT NULL,
    relationship_to_head character varying(60) NOT NULL,
    phone character varying(30),
    is_primary_contact boolean NOT NULL,
    status character varying(30) NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: household_members_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.household_members_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: household_members_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.household_members_id_seq OWNED BY public.household_members.id;


--
-- Name: incident_attachments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.incident_attachments (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    work_order_id integer,
    uploaded_by_user_id integer NOT NULL,
    attachment_kind character varying(30) NOT NULL,
    file_path character varying(255) NOT NULL,
    content_type character varying(60) NOT NULL,
    file_size_bytes integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_incident_attachments_size_pos CHECK ((file_size_bytes > 0))
);


--
-- Name: incident_attachments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.incident_attachments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: incident_attachments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.incident_attachments_id_seq OWNED BY public.incident_attachments.id;


--
-- Name: incident_comments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.incident_comments (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    work_order_id integer,
    author_user_id integer NOT NULL,
    content text NOT NULL,
    is_internal boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: incident_comments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.incident_comments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: incident_comments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.incident_comments_id_seq OWNED BY public.incident_comments.id;


--
-- Name: incident_predictions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.incident_predictions (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    model_version_id integer NOT NULL,
    routing_policy_version_id integer NOT NULL,
    normalized_text text NOT NULL,
    segmented_text text NOT NULL,
    bpe_token_count integer NOT NULL,
    token_overflow boolean NOT NULL,
    raw_logits json NOT NULL,
    calibrated_probabilities json NOT NULL,
    pred_incident_types json NOT NULL,
    pred_priority character varying(30) NOT NULL,
    pred_multiplicity character varying(30) NOT NULL,
    pred_departments json NOT NULL,
    joint_confidence double precision NOT NULL,
    p_emergency double precision NOT NULL,
    expedited_emergency boolean NOT NULL,
    ai_decision character varying(40) NOT NULL,
    ai_reason character varying(80) NOT NULL,
    latency_breakdown_ms json NOT NULL,
    device_used character varying(40) NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: incident_predictions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.incident_predictions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: incident_predictions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.incident_predictions_id_seq OWNED BY public.incident_predictions.id;


--
-- Name: incidents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.incidents (
    id integer NOT NULL,
    tracking_code character varying(40) NOT NULL,
    resident_id integer NOT NULL,
    building_id integer NOT NULL,
    apartment_id integer,
    floor_label character varying(60),
    location_detail character varying(255),
    title character varying(200),
    description text NOT NULL,
    status character varying(40) NOT NULL,
    ai_status character varying(40) NOT NULL,
    routing_mode character varying(40) NOT NULL,
    effective_incident_types json,
    effective_priority character varying(30),
    effective_multiplicity character varying(30),
    is_emergency boolean,
    assigned_department_id integer,
    idempotency_key character varying(120),
    due_at timestamp with time zone,
    resolved_at timestamp with time zone,
    closed_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: incidents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.incidents_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: incidents_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.incidents_id_seq OWNED BY public.incidents.id;


--
-- Name: model_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.model_versions (
    id integer NOT NULL,
    version_tag character varying(80) NOT NULL,
    architecture character varying(120) NOT NULL,
    dataset_manifest_sha256 character varying(64) NOT NULL,
    checkpoint_path character varying(255) NOT NULL,
    calibrator_params json NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: model_versions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.model_versions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: model_versions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.model_versions_id_seq OWNED BY public.model_versions.id;


--
-- Name: notification_recipients; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_recipients (
    id integer NOT NULL,
    notification_id integer NOT NULL,
    user_id integer NOT NULL,
    is_read boolean NOT NULL,
    read_at timestamp with time zone
);


--
-- Name: notification_recipients_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.notification_recipients_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: notification_recipients_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.notification_recipients_id_seq OWNED BY public.notification_recipients.id;


--
-- Name: notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notifications (
    id integer NOT NULL,
    title character varying(200) NOT NULL,
    body text NOT NULL,
    category character varying(40) NOT NULL,
    scope character varying(30) NOT NULL,
    building_id integer,
    related_incident_id integer,
    related_work_order_id integer,
    created_by_user_id integer,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: notifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.notifications_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: notifications_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.notifications_id_seq OWNED BY public.notifications.id;


--
-- Name: occupancy_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.occupancy_records (
    id integer NOT NULL,
    apartment_id integer NOT NULL,
    resident_id integer,
    event_type character varying(40) NOT NULL,
    effective_date date NOT NULL,
    note text,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: occupancy_records_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.occupancy_records_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: occupancy_records_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.occupancy_records_id_seq OWNED BY public.occupancy_records.id;


--
-- Name: permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.permissions (
    id integer NOT NULL,
    code character varying(80) NOT NULL,
    description text
);


--
-- Name: permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.permissions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: permissions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.permissions_id_seq OWNED BY public.permissions.id;


--
-- Name: profile_update_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.profile_update_requests (
    id integer NOT NULL,
    resident_id integer NOT NULL,
    requested_changes json NOT NULL,
    reason text NOT NULL,
    status character varying(30) NOT NULL,
    reviewed_by_user_id integer,
    review_note text,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: profile_update_requests_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.profile_update_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: profile_update_requests_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.profile_update_requests_id_seq OWNED BY public.profile_update_requests.id;


--
-- Name: refresh_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.refresh_tokens (
    id integer NOT NULL,
    user_id integer NOT NULL,
    token_hash character varying(128) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: refresh_tokens_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.refresh_tokens_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: refresh_tokens_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.refresh_tokens_id_seq OWNED BY public.refresh_tokens.id;


--
-- Name: reopen_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.reopen_requests (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    requested_by_user_id integer NOT NULL,
    reason text NOT NULL,
    status character varying(30) NOT NULL,
    reviewed_by_user_id integer,
    review_note text,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: reopen_requests_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.reopen_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: reopen_requests_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.reopen_requests_id_seq OWNED BY public.reopen_requests.id;


--
-- Name: resident_feedback; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.resident_feedback (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    resident_id integer NOT NULL,
    rating integer NOT NULL,
    comment text,
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_resident_feedback_rating_range CHECK (((rating >= 1) AND (rating <= 5)))
);


--
-- Name: resident_feedback_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.resident_feedback_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: resident_feedback_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.resident_feedback_id_seq OWNED BY public.resident_feedback.id;


--
-- Name: residents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.residents (
    id integer NOT NULL,
    user_id integer NOT NULL,
    resident_code character varying(40) NOT NULL,
    apartment_id integer NOT NULL,
    residency_type character varying(30) NOT NULL,
    emergency_contact character varying(140),
    move_in_date date,
    move_out_date date,
    status character varying(30) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: residents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.residents_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: residents_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.residents_id_seq OWNED BY public.residents.id;


--
-- Name: role_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.role_permissions (
    id integer NOT NULL,
    role_id integer NOT NULL,
    permission_id integer NOT NULL
);


--
-- Name: role_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.role_permissions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: role_permissions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.role_permissions_id_seq OWNED BY public.role_permissions.id;


--
-- Name: roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.roles (
    id integer NOT NULL,
    code character varying(40) NOT NULL,
    name character varying(100) NOT NULL,
    description text
);


--
-- Name: roles_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.roles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: roles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.roles_id_seq OWNED BY public.roles.id;


--
-- Name: routing_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.routing_decisions (
    id integer NOT NULL,
    incident_id integer NOT NULL,
    actor_type character varying(20) NOT NULL,
    actor_user_id integer,
    decision character varying(40) NOT NULL,
    reason text NOT NULL,
    selected_incident_types json,
    selected_priority character varying(30),
    selected_multiplicity character varying(30),
    selected_department_ids json,
    is_override boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: routing_decisions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.routing_decisions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: routing_decisions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.routing_decisions_id_seq OWNED BY public.routing_decisions.id;


--
-- Name: routing_policy_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.routing_policy_versions (
    id integer NOT NULL,
    policy_version character varying(80) NOT NULL,
    tau_route double precision NOT NULL,
    tau_emergency double precision NOT NULL,
    rules_summary json NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: routing_policy_versions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.routing_policy_versions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: routing_policy_versions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.routing_policy_versions_id_seq OWNED BY public.routing_policy_versions.id;


--
-- Name: service_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_requests (
    id integer NOT NULL,
    request_code character varying(40) NOT NULL,
    resident_id integer NOT NULL,
    building_id integer NOT NULL,
    apartment_id integer NOT NULL,
    service_category character varying(60) NOT NULL,
    title character varying(200) NOT NULL,
    description text NOT NULL,
    status character varying(30) NOT NULL,
    assigned_department_id integer,
    assigned_employee_id integer,
    resolution_note text,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: service_requests_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.service_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: service_requests_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.service_requests_id_seq OWNED BY public.service_requests.id;


--
-- Name: status_histories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.status_histories (
    id integer NOT NULL,
    entity_type character varying(30) NOT NULL,
    entity_id integer NOT NULL,
    from_status character varying(40),
    to_status character varying(40) NOT NULL,
    changed_by_user_id integer,
    note text,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: status_histories_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.status_histories_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: status_histories_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.status_histories_id_seq OWNED BY public.status_histories.id;


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id integer NOT NULL,
    username character varying(80) NOT NULL,
    email character varying(160) NOT NULL,
    phone character varying(30),
    full_name character varying(140) NOT NULL,
    password_hash character varying(255) NOT NULL,
    role_id integer NOT NULL,
    is_active boolean NOT NULL,
    managed_building_ids json,
    expo_push_token character varying(255),
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: users_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;


--
-- Name: work_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.work_assignments (
    id integer NOT NULL,
    work_order_id integer NOT NULL,
    from_department_id integer,
    to_department_id integer NOT NULL,
    assigned_employee_id integer,
    assigned_by_user_id integer,
    action character varying(40) NOT NULL,
    note text,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: work_assignments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.work_assignments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: work_assignments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.work_assignments_id_seq OWNED BY public.work_assignments.id;


--
-- Name: work_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.work_orders (
    id integer NOT NULL,
    work_order_code character varying(40) NOT NULL,
    incident_id integer NOT NULL,
    department_id integer NOT NULL,
    assigned_employee_id integer,
    title character varying(200) NOT NULL,
    instructions text,
    priority character varying(30) NOT NULL,
    status character varying(40) NOT NULL,
    resolution_summary text,
    due_at timestamp with time zone,
    completed_at timestamp with time zone,
    created_by_user_id integer,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: work_orders_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.work_orders_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: work_orders_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.work_orders_id_seq OWNED BY public.work_orders.id;


--
-- Name: apartments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.apartments ALTER COLUMN id SET DEFAULT nextval('public.apartments_id_seq'::regclass);


--
-- Name: audit_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs ALTER COLUMN id SET DEFAULT nextval('public.audit_logs_id_seq'::regclass);


--
-- Name: buildings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.buildings ALTER COLUMN id SET DEFAULT nextval('public.buildings_id_seq'::regclass);


--
-- Name: departments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments ALTER COLUMN id SET DEFAULT nextval('public.departments_id_seq'::regclass);


--
-- Name: employees id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.employees ALTER COLUMN id SET DEFAULT nextval('public.employees_id_seq'::regclass);


--
-- Name: floors id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.floors ALTER COLUMN id SET DEFAULT nextval('public.floors_id_seq'::regclass);


--
-- Name: household_members id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.household_members ALTER COLUMN id SET DEFAULT nextval('public.household_members_id_seq'::regclass);


--
-- Name: incident_attachments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_attachments ALTER COLUMN id SET DEFAULT nextval('public.incident_attachments_id_seq'::regclass);


--
-- Name: incident_comments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_comments ALTER COLUMN id SET DEFAULT nextval('public.incident_comments_id_seq'::regclass);


--
-- Name: incident_predictions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_predictions ALTER COLUMN id SET DEFAULT nextval('public.incident_predictions_id_seq'::regclass);


--
-- Name: incidents id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents ALTER COLUMN id SET DEFAULT nextval('public.incidents_id_seq'::regclass);


--
-- Name: model_versions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.model_versions ALTER COLUMN id SET DEFAULT nextval('public.model_versions_id_seq'::regclass);


--
-- Name: notification_recipients id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients ALTER COLUMN id SET DEFAULT nextval('public.notification_recipients_id_seq'::regclass);


--
-- Name: notifications id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications ALTER COLUMN id SET DEFAULT nextval('public.notifications_id_seq'::regclass);


--
-- Name: occupancy_records id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.occupancy_records ALTER COLUMN id SET DEFAULT nextval('public.occupancy_records_id_seq'::regclass);


--
-- Name: permissions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.permissions ALTER COLUMN id SET DEFAULT nextval('public.permissions_id_seq'::regclass);


--
-- Name: profile_update_requests id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profile_update_requests ALTER COLUMN id SET DEFAULT nextval('public.profile_update_requests_id_seq'::regclass);


--
-- Name: refresh_tokens id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_tokens ALTER COLUMN id SET DEFAULT nextval('public.refresh_tokens_id_seq'::regclass);


--
-- Name: reopen_requests id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reopen_requests ALTER COLUMN id SET DEFAULT nextval('public.reopen_requests_id_seq'::regclass);


--
-- Name: resident_feedback id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resident_feedback ALTER COLUMN id SET DEFAULT nextval('public.resident_feedback_id_seq'::regclass);


--
-- Name: residents id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.residents ALTER COLUMN id SET DEFAULT nextval('public.residents_id_seq'::regclass);


--
-- Name: role_permissions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions ALTER COLUMN id SET DEFAULT nextval('public.role_permissions_id_seq'::regclass);


--
-- Name: roles id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles ALTER COLUMN id SET DEFAULT nextval('public.roles_id_seq'::regclass);


--
-- Name: routing_decisions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_decisions ALTER COLUMN id SET DEFAULT nextval('public.routing_decisions_id_seq'::regclass);


--
-- Name: routing_policy_versions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_policy_versions ALTER COLUMN id SET DEFAULT nextval('public.routing_policy_versions_id_seq'::regclass);


--
-- Name: service_requests id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests ALTER COLUMN id SET DEFAULT nextval('public.service_requests_id_seq'::regclass);


--
-- Name: status_histories id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_histories ALTER COLUMN id SET DEFAULT nextval('public.status_histories_id_seq'::regclass);


--
-- Name: users id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);


--
-- Name: work_assignments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments ALTER COLUMN id SET DEFAULT nextval('public.work_assignments_id_seq'::regclass);


--
-- Name: work_orders id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders ALTER COLUMN id SET DEFAULT nextval('public.work_orders_id_seq'::regclass);


--
-- Data for Name: alembic_version; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.alembic_version (version_num) VALUES ('0003_optimize_indexes');


--
-- Data for Name: apartments; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.apartments (id, building_id, floor_id, code, area_sqm, bedrooms, occupancy_status, owner_name, tenant_name, created_at, updated_at) VALUES (1, 1, 2, 'A-0501', 72.5, 2, 'occupied', 'Nguyễn Minh Anh', NULL, '2026-12-28 09:43:07.458513+00', '2026-12-28 09:43:07.458513+00');
INSERT INTO public.apartments (id, building_id, floor_id, code, area_sqm, bedrooms, occupancy_status, owner_name, tenant_name, created_at, updated_at) VALUES (2, 1, 3, 'A-0802', 85, 3, 'occupied', 'Trần Quốc Bảo', 'Lê Thị Thu Hà', '2026-12-28 09:43:07.458513+00', '2026-12-28 09:43:07.458513+00');
INSERT INTO public.apartments (id, building_id, floor_id, code, area_sqm, bedrooms, occupancy_status, owner_name, tenant_name, created_at, updated_at) VALUES (3, 1, 4, 'A-1203', 68, 2, 'vacant', 'Phạm Văn Cường', NULL, '2026-12-28 09:43:07.458513+00', '2026-12-28 09:43:07.458513+00');
INSERT INTO public.apartments (id, building_id, floor_id, code, area_sqm, bedrooms, occupancy_status, owner_name, tenant_name, created_at, updated_at) VALUES (4, 2, 6, 'B-0301', 75, 2, 'occupied', 'Võ Hoàng Nam', NULL, '2026-12-28 09:43:07.458513+00', '2026-12-28 09:43:07.458513+00');
INSERT INTO public.apartments (id, building_id, floor_id, code, area_sqm, bedrooms, occupancy_status, owner_name, tenant_name, created_at, updated_at) VALUES (5, 2, 7, 'B-0905', 90, 3, 'maintenance', 'Đặng Ngọc Lan', NULL, '2026-12-28 09:43:07.458513+00', '2026-12-28 09:43:07.458513+00');


--
-- Data for Name: audit_logs; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: buildings; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.buildings (id, code, name, address, total_floors, description, created_at) VALUES (1, 'TOA-A', 'Tòa A - Sunshine Tower', '120 Nguyễn Tất Thành, TP. Quy Nhơn', 15, 'Khối chung cư khu Đông', '2026-12-28 09:43:07.447905+00');
INSERT INTO public.buildings (id, code, name, address, total_floors, description, created_at) VALUES (2, 'TOA-B', 'Tòa B - Riverside Tower', '122 Nguyễn Tất Thành, TP. Quy Nhơn', 12, 'Khối chung cư ven sông', '2026-12-28 09:43:07.447905+00');


--
-- Data for Name: departments; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (1, 'DEPT_ELEC', 'Bộ phận Kỹ thuật Điện', 'electrical', '1900-1001', 'Xử lý sự cố hệ thống điện chiếu sáng, tủ điện, ổ cắm, aptomat', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (2, 'DEPT_PLUMB', 'Bộ phận Cấp thoát nước', 'plumbing', '1900-1002', 'Xử lý rò rỉ, vỡ ống, tắc cống, mất nước, thấm trần do đường ống', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (3, 'DEPT_ELEV', 'Đơn vị Bảo trì Thang máy', 'elevator_vendor', '1900-1003', 'Bảo trì, cứu hộ và sửa chữa hệ thống thang máy, cửa tầng', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (4, 'DEPT_JANIT', 'Bộ phận Vệ sinh Môi trường', 'janitorial', '1900-1004', 'Thu gom rác, khử mùi, vệ sinh hành lang, tầng hầm, khu vực công cộng', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (5, 'DEPT_OPS', 'Bộ phận Vận hành Tòa nhà', 'site_operations', '1900-1005', 'Hỗ trợ vận hành thiết bị chung, thẻ từ, biển báo, điều phối hiện trường', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (6, 'DEPT_SAFE', 'Bộ phận An ninh & PCCC', 'safety_response', '1900-1006', 'Ứng cứu khẩn cấp, an toàn điện cháy nổ, cứu hộ thang máy, an ninh tòa nhà', true, '2026-12-28 09:43:07.464048+00');
INSERT INTO public.departments (id, code, name, ai_label, hotline, description, is_active, created_at) VALUES (7, 'DEPT_CS', 'Bộ phận Chăm sóc Cư dân', NULL, '1900-1007', 'Tiếp nhận yêu cầu dịch vụ hành chính, thẻ xe, giấy phép chuyển đồ', true, '2026-12-28 09:43:07.464048+00');


--
-- Data for Name: employees; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (1, 7, 'NV-ELEC-01', 1, 'Kỹ thuật viên Điện', true, '2026-12-28 09:43:08.302188+00');
INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (2, 8, 'NV-PLUMB-01', 2, 'Kỹ thuật viên Cấp thoát nước', true, '2026-12-28 09:43:08.302188+00');
INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (3, 9, 'NV-ELEV-01', 3, 'Kỹ sư Bảo trì Thang máy', true, '2026-12-28 09:43:08.302188+00');
INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (4, 10, 'NV-JANIT-01', 4, 'Tổ trưởng Vệ sinh Môi trường', true, '2026-12-28 09:43:08.302188+00');
INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (5, 11, 'NV-OPS-01', 5, 'Chuyên viên Vận hành Tòa nhà', true, '2026-12-28 09:43:08.302188+00');
INSERT INTO public.employees (id, user_id, employee_code, department_id, job_title, is_available, created_at) VALUES (6, 12, 'NV-SAFE-01', 6, 'Cán bộ An ninh & PCCC', true, '2026-12-28 09:43:08.302188+00');


--
-- Data for Name: floors; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (1, 1, 1, 'Tầng 1');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (2, 1, 5, 'Tầng 5');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (3, 1, 8, 'Tầng 8');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (4, 1, 12, 'Tầng 12');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (5, 2, 1, 'Tầng 1');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (6, 2, 3, 'Tầng 3');
INSERT INTO public.floors (id, building_id, floor_number, label) VALUES (7, 2, 9, 'Tầng 9');


--
-- Data for Name: household_members; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.household_members (id, apartment_id, full_name, relationship_to_head, phone, is_primary_contact, status, created_at) VALUES (1, 1, 'Nguyễn Minh Anh', 'Chủ hộ', '0912345601', true, 'active', '2026-12-28 09:43:08.313358+00');
INSERT INTO public.household_members (id, apartment_id, full_name, relationship_to_head, phone, is_primary_contact, status, created_at) VALUES (2, 1, 'Nguyễn Hoàng Gia', 'Vợ/Chồng', '0912345699', false, 'active', '2026-12-28 09:43:08.313358+00');
INSERT INTO public.household_members (id, apartment_id, full_name, relationship_to_head, phone, is_primary_contact, status, created_at) VALUES (3, 2, 'Lê Thị Thu Hà', 'Người thuê chính', '0912345602', true, 'active', '2026-12-28 09:43:08.313358+00');
INSERT INTO public.household_members (id, apartment_id, full_name, relationship_to_head, phone, is_primary_contact, status, created_at) VALUES (4, 4, 'Võ Hoàng Nam', 'Chủ hộ', '0912345603', true, 'active', '2026-12-28 09:43:08.313358+00');


--
-- Data for Name: incident_attachments; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: incident_comments; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: incident_predictions; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: incidents; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: model_versions; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.model_versions (id, version_tag, architecture, dataset_manifest_sha256, checkpoint_path, calibrator_params, is_active, created_at) VALUES (1, 'phobert-hru46-P02_v46_cons_prio_dept_llrd', 'PhoBERT Fine-tuning đa nhiệm (Backbone HRU v4.6 + RSU Stage B Routing Policy)', 'c4f67febd8eadb419dccb68e9b15a6d4cd7cc5e7cca5606e24ff684306cba1c1', 'ml/artifacts/phobert_final/best_model.pt', '{"model_id": "phobert-hru46-P02_v46_cons_prio_dept_llrd", "selected_calibrator": "C3_subgroup_corn_temp_bias", "calibrator": {"method": "subgroup_partial_pooling_corn_temperature", "global": {"method": "per_head_temperature", "heads": {"incident_types": {"T": 2.771}, "departments": {"T": 1.9788}, "overall_priority": {"T": 1.5828, "corn_temps": [1.4091, 1.5995, 1.2108], "corn_biases": [0.286, 0.4128, 0.1741]}, "multiplicity": {"T": 1.1455}}}, "clean": {"method": "per_head_temperature", "heads": {"incident_types": {"T": 2.6044}, "departments": {"T": 1.8553}, "overall_priority": {"T": 1.5533, "corn_temps": [1.4405, 1.5718, 1.1473], "corn_biases": [0.2389, 0.333, 0.1104]}, "multiplicity": {"T": 1.0761}}}, "noisy": {"method": "per_head_temperature", "heads": {"incident_types": {"T": 3.1536}, "departments": {"T": 2.2748}, "overall_priority": {"T": 1.6704, "corn_temps": [1.2956, 1.6639, 1.3577], "corn_biases": [0.436, 0.6485, 0.3357]}, "multiplicity": {"T": 1.3021}}}}}', true, '2026-12-28 09:43:08.316906+00');


--
-- Data for Name: notification_recipients; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.notification_recipients (id, notification_id, user_id, is_read, read_at) VALUES (1, 1, 4, false, NULL);
INSERT INTO public.notification_recipients (id, notification_id, user_id, is_read, read_at) VALUES (2, 1, 5, false, NULL);
INSERT INTO public.notification_recipients (id, notification_id, user_id, is_read, read_at) VALUES (3, 1, 6, false, NULL);


--
-- Data for Name: notifications; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.notifications (id, title, body, category, scope, building_id, related_incident_id, related_work_order_id, created_by_user_id, created_at) VALUES (1, 'Thông báo vận hành hệ thống tiếp nhận phản ánh cư dân', 'Ban quản lý kính thông báo hệ thống phản ánh thông minh hỗ trợ phân loại và điều phối nhanh đã chính thức đi vào hoạt động.', 'announcement', 'all', NULL, NULL, NULL, 1, '2026-12-28 09:43:08.318906+00');


--
-- Data for Name: occupancy_records; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.occupancy_records (id, apartment_id, resident_id, event_type, effective_date, note, created_at) VALUES (1, 1, 1, 'move_in', '2024-03-01', 'Nhận bàn giao căn hộ A-0501', '2026-12-28 09:43:08.321421+00');
INSERT INTO public.occupancy_records (id, apartment_id, resident_id, event_type, effective_date, note, created_at) VALUES (2, 2, 2, 'move_in', '2025-01-15', 'Hợp đồng thuê 12 tháng', '2026-12-28 09:43:08.321421+00');
INSERT INTO public.occupancy_records (id, apartment_id, resident_id, event_type, effective_date, note, created_at) VALUES (3, 4, 3, 'move_in', '2023-09-10', 'Nhận bàn giao căn hộ B-0301', '2026-12-28 09:43:08.321421+00');


--
-- Data for Name: permissions; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.permissions (id, code, description) VALUES (1, 'incident:create', 'incident:create');
INSERT INTO public.permissions (id, code, description) VALUES (2, 'incident:read_own', 'incident:read_own');
INSERT INTO public.permissions (id, code, description) VALUES (3, 'incident:read_building', 'incident:read_building');
INSERT INTO public.permissions (id, code, description) VALUES (4, 'incident:review_ai', 'incident:review_ai');
INSERT INTO public.permissions (id, code, description) VALUES (5, 'work_order:manage', 'work_order:manage');
INSERT INTO public.permissions (id, code, description) VALUES (6, 'work_order:execute', 'work_order:execute');
INSERT INTO public.permissions (id, code, description) VALUES (7, 'resident:manage', 'resident:manage');
INSERT INTO public.permissions (id, code, description) VALUES (8, 'building:manage', 'building:manage');
INSERT INTO public.permissions (id, code, description) VALUES (9, 'department:manage', 'department:manage');
INSERT INTO public.permissions (id, code, description) VALUES (10, 'notification:broadcast', 'notification:broadcast');
INSERT INTO public.permissions (id, code, description) VALUES (11, 'service:manage', 'service:manage');
INSERT INTO public.permissions (id, code, description) VALUES (12, 'analytics:read', 'analytics:read');
INSERT INTO public.permissions (id, code, description) VALUES (13, 'audit:read', 'audit:read');


--
-- Data for Name: profile_update_requests; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: refresh_tokens; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: reopen_requests; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: resident_feedback; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: residents; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.residents (id, user_id, resident_code, apartment_id, residency_type, emergency_contact, move_in_date, move_out_date, status, created_at, updated_at) VALUES (1, 4, 'CD-A0501', 1, 'owner', 'Nguyễn Văn Hùng - 0912000111', '2024-03-01', NULL, 'active', '2026-12-28 09:43:08.306842+00', '2026-12-28 09:43:08.306842+00');
INSERT INTO public.residents (id, user_id, resident_code, apartment_id, residency_type, emergency_contact, move_in_date, move_out_date, status, created_at, updated_at) VALUES (2, 5, 'CD-A0802', 2, 'tenant', 'Lê Văn Tùng - 0912000222', '2025-01-15', NULL, 'active', '2026-12-28 09:43:08.306842+00', '2026-12-28 09:43:08.306842+00');
INSERT INTO public.residents (id, user_id, resident_code, apartment_id, residency_type, emergency_contact, move_in_date, move_out_date, status, created_at, updated_at) VALUES (3, 6, 'CD-B0301', 4, 'owner', 'Võ Thị Mai - 0912000333', '2023-09-10', NULL, 'active', '2026-12-28 09:43:08.306842+00', '2026-12-28 09:43:08.306842+00');


--
-- Data for Name: role_permissions; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (1, 1, 1);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (2, 1, 2);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (3, 3, 6);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (4, 2, 3);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (5, 2, 4);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (6, 2, 5);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (7, 2, 7);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (8, 2, 8);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (9, 2, 9);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (10, 2, 10);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (11, 2, 11);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (12, 2, 12);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (13, 2, 13);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (14, 4, 1);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (15, 4, 2);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (16, 4, 3);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (17, 4, 4);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (18, 4, 5);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (19, 4, 6);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (20, 4, 7);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (21, 4, 8);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (22, 4, 9);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (23, 4, 10);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (24, 4, 11);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (25, 4, 12);
INSERT INTO public.role_permissions (id, role_id, permission_id) VALUES (26, 4, 13);


--
-- Data for Name: roles; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.roles (id, code, name, description) VALUES (1, 'resident', 'Cư dân', 'Gửi và theo dõi phản ánh, hồ sơ cá nhân, dịch vụ cư dân');
INSERT INTO public.roles (id, code, name, description) VALUES (2, 'manager', 'Ban quản lý tòa nhà', 'Quản trị tòa nhà, cư dân, xem xét phản ánh, phân công công việc và thống kê');
INSERT INTO public.roles (id, code, name, description) VALUES (3, 'employee', 'Nhân viên bộ phận', 'Tiếp nhận, xử lý, cập nhật tiến độ và báo cáo hoàn thành công việc được giao');
INSERT INTO public.roles (id, code, name, description) VALUES (4, 'admin', 'Quản trị kỹ thuật', 'Quản trị cấu hình hệ thống kỹ thuật toàn cục');


--
-- Data for Name: routing_decisions; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: routing_policy_versions; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.routing_policy_versions (id, policy_version, tau_route, tau_emergency, rules_summary, is_active, created_at) VALUES (1, 'selective-routing-rsu-stageB', 0.6, 0.12, '[]', true, '2026-12-28 09:43:08.324421+00');


--
-- Data for Name: service_requests; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.service_requests (id, request_code, resident_id, building_id, apartment_id, service_category, title, description, status, assigned_department_id, assigned_employee_id, resolution_note, created_at, updated_at) VALUES (1, 'DV-2026-00001', 1, 1, 1, 'parking_card', 'Đăng ký cấp thêm 01 thẻ gửi xe máy', 'Gia đình mới mua thêm 01 xe máy biển số 77-G1 123.45, đề nghị BQL cấp thẻ gửi xe tầng hầm B1.', 'received', 7, NULL, NULL, '2026-12-28 09:43:08.330522+00', '2026-12-28 09:43:08.330522+00');


--
-- Data for Name: status_histories; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: users; Type: TABLE DATA; Schema: public; Owner: -
--

INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (1, 'manager_a', 'manager.a@chungcu.vn', '0901000001', 'Nguyễn Văn Minh', '$2b$12$wFUiNCXPtlGZsZPSyDKvTeXkEfXe4MKeP4husjao/iScxv8.vb1R6', 2, true, '[1, 2]', NULL, '2026-12-28 09:43:08.295662+00', '2026-12-28 09:43:08.295662+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (2, 'manager_b', 'manager.b@chungcu.vn', '0901000002', 'Lê Thị Bình', '$2b$12$wFUiNCXPtlGZsZPSyDKvTeXkEfXe4MKeP4husjao/iScxv8.vb1R6', 2, true, '[2]', NULL, '2026-12-28 09:43:08.295662+00', '2026-12-28 09:43:08.295662+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (3, 'admin', 'admin@chungcu.vn', '0901000000', 'Phạm Minh Quân', '$2b$12$Pcu/pzRrzEljn0VjHmmoeO4SlyXA3tN7L5CN4XMyh4eLBRh1ecJOe', 4, true, '[1, 2]', NULL, '2026-12-28 09:43:08.295662+00', '2026-12-28 09:43:08.295662+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (4, 'resident_a1', 'minhanh@chungcu.vn', '0912345601', 'Nguyễn Minh Anh', '$2b$12$krYGd.NyFM2cGwFsEbTfuuBXjK.lSoFUiXJwlTha0XyZqn75bZiV6', 1, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (5, 'resident_a2', 'thuha@chungcu.vn', '0912345602', 'Lê Thị Thu Hà', '$2b$12$krYGd.NyFM2cGwFsEbTfuuBXjK.lSoFUiXJwlTha0XyZqn75bZiV6', 1, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (6, 'resident_b1', 'hoangnam@chungcu.vn', '0912345603', 'Võ Hoàng Nam', '$2b$12$krYGd.NyFM2cGwFsEbTfuuBXjK.lSoFUiXJwlTha0XyZqn75bZiV6', 1, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (7, 'emp_elec', 'elec@chungcu.vn', '0981000011', 'Trần Văn Nam', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (8, 'emp_plumb', 'plumb@chungcu.vn', '0981000012', 'Phạm Quang Huy', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (9, 'emp_elev', 'elev@chungcu.vn', '0981000013', 'Hoàng Thanh Tùng', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (10, 'emp_janit', 'janit@chungcu.vn', '0981000014', 'Vũ Thị Mai', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (11, 'emp_ops', 'ops@chungcu.vn', '0981000015', 'Bùi Quốc Khánh', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');
INSERT INTO public.users (id, username, email, phone, full_name, password_hash, role_id, is_active, managed_building_ids, expo_push_token, created_at, updated_at) VALUES (12, 'emp_safety', 'safety@chungcu.vn', '0981000016', 'Đỗ Văn Hùng', '$2b$12$nvhNRcABu7RMHq5dYENkfOQQQ720LUE.AKHH4rce3K9RmsVLgxcfy', 3, true, '[]', NULL, '2026-12-28 09:43:08.299668+00', '2026-12-28 09:43:08.299668+00');


--
-- Data for Name: work_assignments; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Data for Name: work_orders; Type: TABLE DATA; Schema: public; Owner: -
--



--
-- Name: apartments_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.apartments_id_seq', 5, true);


--
-- Name: audit_logs_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.audit_logs_id_seq', 1, false);


--
-- Name: buildings_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.buildings_id_seq', 2, true);


--
-- Name: departments_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.departments_id_seq', 7, true);


--
-- Name: employees_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.employees_id_seq', 6, true);


--
-- Name: floors_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.floors_id_seq', 7, true);


--
-- Name: household_members_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.household_members_id_seq', 4, true);


--
-- Name: incident_attachments_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.incident_attachments_id_seq', 1, false);


--
-- Name: incident_comments_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.incident_comments_id_seq', 1, false);


--
-- Name: incident_predictions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.incident_predictions_id_seq', 1, false);


--
-- Name: incidents_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.incidents_id_seq', 1, false);


--
-- Name: model_versions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.model_versions_id_seq', 1, true);


--
-- Name: notification_recipients_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.notification_recipients_id_seq', 3, true);


--
-- Name: notifications_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.notifications_id_seq', 1, true);


--
-- Name: occupancy_records_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.occupancy_records_id_seq', 3, true);


--
-- Name: permissions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.permissions_id_seq', 13, true);


--
-- Name: profile_update_requests_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.profile_update_requests_id_seq', 1, false);


--
-- Name: refresh_tokens_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.refresh_tokens_id_seq', 1, false);


--
-- Name: reopen_requests_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.reopen_requests_id_seq', 1, false);


--
-- Name: resident_feedback_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.resident_feedback_id_seq', 1, false);


--
-- Name: residents_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.residents_id_seq', 3, true);


--
-- Name: role_permissions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.role_permissions_id_seq', 26, true);


--
-- Name: roles_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.roles_id_seq', 4, true);


--
-- Name: routing_decisions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.routing_decisions_id_seq', 1, false);


--
-- Name: routing_policy_versions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.routing_policy_versions_id_seq', 1, true);


--
-- Name: service_requests_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.service_requests_id_seq', 1, true);


--
-- Name: status_histories_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.status_histories_id_seq', 1, false);


--
-- Name: users_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.users_id_seq', 12, true);


--
-- Name: work_assignments_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.work_assignments_id_seq', 1, false);


--
-- Name: work_orders_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.work_orders_id_seq', 1, false);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: apartments apartments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.apartments
    ADD CONSTRAINT apartments_pkey PRIMARY KEY (id);


--
-- Name: audit_logs audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);


--
-- Name: buildings buildings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.buildings
    ADD CONSTRAINT buildings_pkey PRIMARY KEY (id);


--
-- Name: departments departments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments
    ADD CONSTRAINT departments_pkey PRIMARY KEY (id);


--
-- Name: employees employees_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.employees
    ADD CONSTRAINT employees_pkey PRIMARY KEY (id);


--
-- Name: employees employees_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.employees
    ADD CONSTRAINT employees_user_id_key UNIQUE (user_id);


--
-- Name: floors floors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.floors
    ADD CONSTRAINT floors_pkey PRIMARY KEY (id);


--
-- Name: household_members household_members_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.household_members
    ADD CONSTRAINT household_members_pkey PRIMARY KEY (id);


--
-- Name: incident_attachments incident_attachments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_attachments
    ADD CONSTRAINT incident_attachments_pkey PRIMARY KEY (id);


--
-- Name: incident_comments incident_comments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_comments
    ADD CONSTRAINT incident_comments_pkey PRIMARY KEY (id);


--
-- Name: incident_predictions incident_predictions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_predictions
    ADD CONSTRAINT incident_predictions_pkey PRIMARY KEY (id);


--
-- Name: incidents incidents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_pkey PRIMARY KEY (id);


--
-- Name: model_versions model_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.model_versions
    ADD CONSTRAINT model_versions_pkey PRIMARY KEY (id);


--
-- Name: model_versions model_versions_version_tag_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.model_versions
    ADD CONSTRAINT model_versions_version_tag_key UNIQUE (version_tag);


--
-- Name: notification_recipients notification_recipients_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT notification_recipients_pkey PRIMARY KEY (id);


--
-- Name: notifications notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);


--
-- Name: occupancy_records occupancy_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.occupancy_records
    ADD CONSTRAINT occupancy_records_pkey PRIMARY KEY (id);


--
-- Name: permissions permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.permissions
    ADD CONSTRAINT permissions_pkey PRIMARY KEY (id);


--
-- Name: profile_update_requests profile_update_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profile_update_requests
    ADD CONSTRAINT profile_update_requests_pkey PRIMARY KEY (id);


--
-- Name: refresh_tokens refresh_tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_pkey PRIMARY KEY (id);


--
-- Name: reopen_requests reopen_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reopen_requests
    ADD CONSTRAINT reopen_requests_pkey PRIMARY KEY (id);


--
-- Name: resident_feedback resident_feedback_incident_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resident_feedback
    ADD CONSTRAINT resident_feedback_incident_id_key UNIQUE (incident_id);


--
-- Name: resident_feedback resident_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resident_feedback
    ADD CONSTRAINT resident_feedback_pkey PRIMARY KEY (id);


--
-- Name: residents residents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.residents
    ADD CONSTRAINT residents_pkey PRIMARY KEY (id);


--
-- Name: residents residents_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.residents
    ADD CONSTRAINT residents_user_id_key UNIQUE (user_id);


--
-- Name: role_permissions role_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_pkey PRIMARY KEY (id);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (id);


--
-- Name: routing_decisions routing_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_decisions
    ADD CONSTRAINT routing_decisions_pkey PRIMARY KEY (id);


--
-- Name: routing_policy_versions routing_policy_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_policy_versions
    ADD CONSTRAINT routing_policy_versions_pkey PRIMARY KEY (id);


--
-- Name: routing_policy_versions routing_policy_versions_policy_version_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_policy_versions
    ADD CONSTRAINT routing_policy_versions_policy_version_key UNIQUE (policy_version);


--
-- Name: service_requests service_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_pkey PRIMARY KEY (id);


--
-- Name: status_histories status_histories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_histories
    ADD CONSTRAINT status_histories_pkey PRIMARY KEY (id);


--
-- Name: apartments uq_building_apartment_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.apartments
    ADD CONSTRAINT uq_building_apartment_code UNIQUE (building_id, code);


--
-- Name: floors uq_building_floor; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.floors
    ADD CONSTRAINT uq_building_floor UNIQUE (building_id, floor_number);


--
-- Name: incidents uq_incident_resident_idempotency; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT uq_incident_resident_idempotency UNIQUE (resident_id, idempotency_key);


--
-- Name: notification_recipients uq_notif_user; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT uq_notif_user UNIQUE (notification_id, user_id);


--
-- Name: role_permissions uq_role_perm; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT uq_role_perm UNIQUE (role_id, permission_id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: work_assignments work_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_pkey PRIMARY KEY (id);


--
-- Name: work_orders work_orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders
    ADD CONSTRAINT work_orders_pkey PRIMARY KEY (id);


--
-- Name: ix_apartments_building_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_apartments_building_id ON public.apartments USING btree (building_id);


--
-- Name: ix_apartments_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_apartments_code ON public.apartments USING btree (code);


--
-- Name: ix_apartments_floor_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_apartments_floor_id ON public.apartments USING btree (floor_id);


--
-- Name: ix_audit_logs_action; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_action ON public.audit_logs USING btree (action);


--
-- Name: ix_audit_logs_actor_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_actor_user_id ON public.audit_logs USING btree (actor_user_id);


--
-- Name: ix_audit_logs_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_created_at ON public.audit_logs USING btree (created_at);


--
-- Name: ix_audit_logs_entity_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_entity_created ON public.audit_logs USING btree (entity_type, entity_id, created_at DESC);


--
-- Name: ix_buildings_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_buildings_code ON public.buildings USING btree (code);


--
-- Name: ix_departments_ai_label; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_departments_ai_label ON public.departments USING btree (ai_label);


--
-- Name: ix_departments_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_departments_code ON public.departments USING btree (code);


--
-- Name: ix_employees_department_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_employees_department_id ON public.employees USING btree (department_id);


--
-- Name: ix_employees_employee_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_employees_employee_code ON public.employees USING btree (employee_code);


--
-- Name: ix_floors_building_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_floors_building_id ON public.floors USING btree (building_id);


--
-- Name: ix_household_members_apartment_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_household_members_apartment_id ON public.household_members USING btree (apartment_id);


--
-- Name: ix_incident_attachments_incident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incident_attachments_incident_id ON public.incident_attachments USING btree (incident_id);


--
-- Name: ix_incident_attachments_work_order_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incident_attachments_work_order_id ON public.incident_attachments USING btree (work_order_id);


--
-- Name: ix_incident_comments_incident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incident_comments_incident_id ON public.incident_comments USING btree (incident_id);


--
-- Name: ix_incident_preds_incident_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incident_preds_incident_created ON public.incident_predictions USING btree (incident_id, created_at DESC);


--
-- Name: ix_incidents_apartment_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_apartment_id ON public.incidents USING btree (apartment_id);


--
-- Name: ix_incidents_assigned_department_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_assigned_department_id ON public.incidents USING btree (assigned_department_id);


--
-- Name: ix_incidents_bldg_status_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_bldg_status_created ON public.incidents USING btree (building_id, status, created_at DESC);


--
-- Name: ix_incidents_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_created_at ON public.incidents USING btree (created_at);


--
-- Name: ix_incidents_effective_priority; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_effective_priority ON public.incidents USING btree (effective_priority);


--
-- Name: ix_incidents_emergency_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_emergency_status ON public.incidents USING btree (is_emergency, status, created_at DESC);


--
-- Name: ix_incidents_open_due_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_open_due_at ON public.incidents USING btree (building_id, due_at) WHERE ((status)::text <> ALL ((ARRAY['resolved'::character varying, 'closed'::character varying])::text[]));


--
-- Name: ix_incidents_resident_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_resident_created ON public.incidents USING btree (resident_id, created_at DESC);


--
-- Name: ix_incidents_review_queue; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_review_queue ON public.incidents USING btree (is_emergency DESC, created_at DESC, building_id) WHERE ((status)::text = 'pending_manager_review'::text);


--
-- Name: ix_incidents_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_incidents_status ON public.incidents USING btree (status);


--
-- Name: ix_incidents_tracking_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_incidents_tracking_code ON public.incidents USING btree (tracking_code);


--
-- Name: ix_notif_recip_user_unread; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notif_recip_user_unread ON public.notification_recipients USING btree (user_id, is_read, id DESC);


--
-- Name: ix_notification_recipients_is_read; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_recipients_is_read ON public.notification_recipients USING btree (is_read);


--
-- Name: ix_notification_recipients_notification_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_recipients_notification_id ON public.notification_recipients USING btree (notification_id);


--
-- Name: ix_notifications_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notifications_created_at ON public.notifications USING btree (created_at);


--
-- Name: ix_occupancy_records_apartment_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_occupancy_records_apartment_id ON public.occupancy_records USING btree (apartment_id);


--
-- Name: ix_permissions_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_permissions_code ON public.permissions USING btree (code);


--
-- Name: ix_profile_update_requests_resident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_profile_update_requests_resident_id ON public.profile_update_requests USING btree (resident_id);


--
-- Name: ix_refresh_tokens_token_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_refresh_tokens_token_hash ON public.refresh_tokens USING btree (token_hash);


--
-- Name: ix_refresh_tokens_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_refresh_tokens_user_id ON public.refresh_tokens USING btree (user_id);


--
-- Name: ix_reopen_requests_incident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reopen_requests_incident_id ON public.reopen_requests USING btree (incident_id);


--
-- Name: ix_residents_apartment_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_residents_apartment_id ON public.residents USING btree (apartment_id);


--
-- Name: ix_residents_resident_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_residents_resident_code ON public.residents USING btree (resident_code);


--
-- Name: ix_roles_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_roles_code ON public.roles USING btree (code);


--
-- Name: ix_routing_decisions_incident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_routing_decisions_incident_id ON public.routing_decisions USING btree (incident_id);


--
-- Name: ix_service_requests_building_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_requests_building_id ON public.service_requests USING btree (building_id);


--
-- Name: ix_service_requests_request_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_service_requests_request_code ON public.service_requests USING btree (request_code);


--
-- Name: ix_service_requests_resident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_requests_resident_id ON public.service_requests USING btree (resident_id);


--
-- Name: ix_service_requests_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_requests_status ON public.service_requests USING btree (status);


--
-- Name: ix_status_hist_entity_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_status_hist_entity_created ON public.status_histories USING btree (entity_type, entity_id, created_at);


--
-- Name: ix_status_histories_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_status_histories_entity_id ON public.status_histories USING btree (entity_id);


--
-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);


--
-- Name: ix_users_role_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_role_id ON public.users USING btree (role_id);


--
-- Name: ix_users_username; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_users_username ON public.users USING btree (username);


--
-- Name: ix_work_assignments_work_order_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_assignments_work_order_id ON public.work_assignments USING btree (work_order_id);


--
-- Name: ix_work_orders_dept_status_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_orders_dept_status_created ON public.work_orders USING btree (department_id, status, created_at DESC);


--
-- Name: ix_work_orders_emp_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_orders_emp_status ON public.work_orders USING btree (assigned_employee_id, status);


--
-- Name: ix_work_orders_incident_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_orders_incident_id ON public.work_orders USING btree (incident_id);


--
-- Name: ix_work_orders_open_due_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_orders_open_due_at ON public.work_orders USING btree (due_at, department_id) WHERE ((status)::text <> ALL ((ARRAY['completed'::character varying, 'cancelled'::character varying])::text[]));


--
-- Name: ix_work_orders_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_work_orders_status ON public.work_orders USING btree (status);


--
-- Name: ix_work_orders_work_order_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_work_orders_work_order_code ON public.work_orders USING btree (work_order_code);


--
-- Name: apartments apartments_building_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.apartments
    ADD CONSTRAINT apartments_building_id_fkey FOREIGN KEY (building_id) REFERENCES public.buildings(id) ON DELETE CASCADE;


--
-- Name: apartments apartments_floor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.apartments
    ADD CONSTRAINT apartments_floor_id_fkey FOREIGN KEY (floor_id) REFERENCES public.floors(id) ON DELETE CASCADE;


--
-- Name: audit_logs audit_logs_actor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES public.users(id);


--
-- Name: employees employees_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.employees
    ADD CONSTRAINT employees_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.departments(id);


--
-- Name: employees employees_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.employees
    ADD CONSTRAINT employees_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: floors floors_building_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.floors
    ADD CONSTRAINT floors_building_id_fkey FOREIGN KEY (building_id) REFERENCES public.buildings(id) ON DELETE CASCADE;


--
-- Name: household_members household_members_apartment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.household_members
    ADD CONSTRAINT household_members_apartment_id_fkey FOREIGN KEY (apartment_id) REFERENCES public.apartments(id) ON DELETE CASCADE;


--
-- Name: incident_attachments incident_attachments_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_attachments
    ADD CONSTRAINT incident_attachments_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: incident_attachments incident_attachments_uploaded_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_attachments
    ADD CONSTRAINT incident_attachments_uploaded_by_user_id_fkey FOREIGN KEY (uploaded_by_user_id) REFERENCES public.users(id);


--
-- Name: incident_attachments incident_attachments_work_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_attachments
    ADD CONSTRAINT incident_attachments_work_order_id_fkey FOREIGN KEY (work_order_id) REFERENCES public.work_orders(id) ON DELETE SET NULL;


--
-- Name: incident_comments incident_comments_author_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_comments
    ADD CONSTRAINT incident_comments_author_user_id_fkey FOREIGN KEY (author_user_id) REFERENCES public.users(id);


--
-- Name: incident_comments incident_comments_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_comments
    ADD CONSTRAINT incident_comments_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: incident_comments incident_comments_work_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_comments
    ADD CONSTRAINT incident_comments_work_order_id_fkey FOREIGN KEY (work_order_id) REFERENCES public.work_orders(id) ON DELETE SET NULL;


--
-- Name: incident_predictions incident_predictions_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_predictions
    ADD CONSTRAINT incident_predictions_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: incident_predictions incident_predictions_model_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_predictions
    ADD CONSTRAINT incident_predictions_model_version_id_fkey FOREIGN KEY (model_version_id) REFERENCES public.model_versions(id);


--
-- Name: incident_predictions incident_predictions_routing_policy_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incident_predictions
    ADD CONSTRAINT incident_predictions_routing_policy_version_id_fkey FOREIGN KEY (routing_policy_version_id) REFERENCES public.routing_policy_versions(id);


--
-- Name: incidents incidents_apartment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_apartment_id_fkey FOREIGN KEY (apartment_id) REFERENCES public.apartments(id);


--
-- Name: incidents incidents_assigned_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_assigned_department_id_fkey FOREIGN KEY (assigned_department_id) REFERENCES public.departments(id);


--
-- Name: incidents incidents_building_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_building_id_fkey FOREIGN KEY (building_id) REFERENCES public.buildings(id);


--
-- Name: incidents incidents_resident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_resident_id_fkey FOREIGN KEY (resident_id) REFERENCES public.residents(id);


--
-- Name: notification_recipients notification_recipients_notification_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT notification_recipients_notification_id_fkey FOREIGN KEY (notification_id) REFERENCES public.notifications(id) ON DELETE CASCADE;


--
-- Name: notification_recipients notification_recipients_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT notification_recipients_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: notifications notifications_building_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_building_id_fkey FOREIGN KEY (building_id) REFERENCES public.buildings(id);


--
-- Name: notifications notifications_created_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_created_by_user_id_fkey FOREIGN KEY (created_by_user_id) REFERENCES public.users(id);


--
-- Name: notifications notifications_related_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_related_incident_id_fkey FOREIGN KEY (related_incident_id) REFERENCES public.incidents(id) ON DELETE SET NULL;


--
-- Name: notifications notifications_related_work_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_related_work_order_id_fkey FOREIGN KEY (related_work_order_id) REFERENCES public.work_orders(id) ON DELETE SET NULL;


--
-- Name: occupancy_records occupancy_records_apartment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.occupancy_records
    ADD CONSTRAINT occupancy_records_apartment_id_fkey FOREIGN KEY (apartment_id) REFERENCES public.apartments(id) ON DELETE CASCADE;


--
-- Name: occupancy_records occupancy_records_resident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.occupancy_records
    ADD CONSTRAINT occupancy_records_resident_id_fkey FOREIGN KEY (resident_id) REFERENCES public.residents(id) ON DELETE SET NULL;


--
-- Name: profile_update_requests profile_update_requests_resident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profile_update_requests
    ADD CONSTRAINT profile_update_requests_resident_id_fkey FOREIGN KEY (resident_id) REFERENCES public.residents(id) ON DELETE CASCADE;


--
-- Name: profile_update_requests profile_update_requests_reviewed_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profile_update_requests
    ADD CONSTRAINT profile_update_requests_reviewed_by_user_id_fkey FOREIGN KEY (reviewed_by_user_id) REFERENCES public.users(id);


--
-- Name: refresh_tokens refresh_tokens_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: reopen_requests reopen_requests_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reopen_requests
    ADD CONSTRAINT reopen_requests_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: reopen_requests reopen_requests_requested_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reopen_requests
    ADD CONSTRAINT reopen_requests_requested_by_user_id_fkey FOREIGN KEY (requested_by_user_id) REFERENCES public.users(id);


--
-- Name: reopen_requests reopen_requests_reviewed_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reopen_requests
    ADD CONSTRAINT reopen_requests_reviewed_by_user_id_fkey FOREIGN KEY (reviewed_by_user_id) REFERENCES public.users(id);


--
-- Name: resident_feedback resident_feedback_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resident_feedback
    ADD CONSTRAINT resident_feedback_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: resident_feedback resident_feedback_resident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resident_feedback
    ADD CONSTRAINT resident_feedback_resident_id_fkey FOREIGN KEY (resident_id) REFERENCES public.residents(id);


--
-- Name: residents residents_apartment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.residents
    ADD CONSTRAINT residents_apartment_id_fkey FOREIGN KEY (apartment_id) REFERENCES public.apartments(id);


--
-- Name: residents residents_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.residents
    ADD CONSTRAINT residents_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: role_permissions role_permissions_permission_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_permission_id_fkey FOREIGN KEY (permission_id) REFERENCES public.permissions(id) ON DELETE CASCADE;


--
-- Name: role_permissions role_permissions_role_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.roles(id) ON DELETE CASCADE;


--
-- Name: routing_decisions routing_decisions_actor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_decisions
    ADD CONSTRAINT routing_decisions_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES public.users(id);


--
-- Name: routing_decisions routing_decisions_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.routing_decisions
    ADD CONSTRAINT routing_decisions_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- Name: service_requests service_requests_apartment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_apartment_id_fkey FOREIGN KEY (apartment_id) REFERENCES public.apartments(id);


--
-- Name: service_requests service_requests_assigned_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_assigned_department_id_fkey FOREIGN KEY (assigned_department_id) REFERENCES public.departments(id);


--
-- Name: service_requests service_requests_assigned_employee_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_assigned_employee_id_fkey FOREIGN KEY (assigned_employee_id) REFERENCES public.employees(id);


--
-- Name: service_requests service_requests_building_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_building_id_fkey FOREIGN KEY (building_id) REFERENCES public.buildings(id);


--
-- Name: service_requests service_requests_resident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_requests
    ADD CONSTRAINT service_requests_resident_id_fkey FOREIGN KEY (resident_id) REFERENCES public.residents(id);


--
-- Name: status_histories status_histories_changed_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_histories
    ADD CONSTRAINT status_histories_changed_by_user_id_fkey FOREIGN KEY (changed_by_user_id) REFERENCES public.users(id);


--
-- Name: users users_role_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.roles(id);


--
-- Name: work_assignments work_assignments_assigned_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_assigned_by_user_id_fkey FOREIGN KEY (assigned_by_user_id) REFERENCES public.users(id);


--
-- Name: work_assignments work_assignments_assigned_employee_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_assigned_employee_id_fkey FOREIGN KEY (assigned_employee_id) REFERENCES public.employees(id);


--
-- Name: work_assignments work_assignments_from_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_from_department_id_fkey FOREIGN KEY (from_department_id) REFERENCES public.departments(id);


--
-- Name: work_assignments work_assignments_to_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_to_department_id_fkey FOREIGN KEY (to_department_id) REFERENCES public.departments(id);


--
-- Name: work_assignments work_assignments_work_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_assignments
    ADD CONSTRAINT work_assignments_work_order_id_fkey FOREIGN KEY (work_order_id) REFERENCES public.work_orders(id) ON DELETE CASCADE;


--
-- Name: work_orders work_orders_assigned_employee_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders
    ADD CONSTRAINT work_orders_assigned_employee_id_fkey FOREIGN KEY (assigned_employee_id) REFERENCES public.employees(id);


--
-- Name: work_orders work_orders_created_by_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders
    ADD CONSTRAINT work_orders_created_by_user_id_fkey FOREIGN KEY (created_by_user_id) REFERENCES public.users(id);


--
-- Name: work_orders work_orders_department_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders
    ADD CONSTRAINT work_orders_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.departments(id);


--
-- Name: work_orders work_orders_incident_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_orders
    ADD CONSTRAINT work_orders_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--
