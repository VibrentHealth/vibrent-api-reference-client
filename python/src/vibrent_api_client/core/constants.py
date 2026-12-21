"""
Constants for Vibrent Health API Client

This module contains all the API endpoints, status codes, and other constants
used throughout the application.
"""

# API Endpoints
class APIEndpoints:
    """API endpoint constants"""

    # Survey endpoints
    SURVEYS = "/api/ext/forms"

    # Export endpoints - Survey (v1)
    EXPORT_REQUEST = "/api/ext/export/survey/{survey_id}/request"

    # Export endpoints - Survey (v2) with wide format support
    EXPORT_REQUEST_V2 = "/api/ext/export/v2/survey/{survey_id}/request"

    # Export endpoints - Survey (bulk, multiple surveys in one call)
    BULK_SURVEY_EXPORT_REQUEST = "/api/ext/export/survey/request"

    # Export endpoints - EHR (single-participant)
    EHR_EXPORT_REQUEST = "/api/ext/export/ehr/{participant_id}/request"

    # Export endpoints - EHR (multi-participant)
    EHR_MULTI_EXPORT_REQUEST = "/api/ext/export/ehr/request"

    # Export endpoints - Device (single-participant)
    DEVICE_EXPORT_REQUEST = "/api/ext/export/device/{participant_id}/request"

    # Export endpoints - Device (multi-participant)
    DEVICE_MULTI_EXPORT_REQUEST = "/api/ext/export/device/request"

    # Export endpoints - Participant Profiles (User Properties)
    PARTICIPANT_PROFILES_EXPORT_REQUEST = "/api/ext/export/participantProfiles/request"

    # Export endpoints - Communication Events
    COMMUNICATION_EVENTS_EXPORT_REQUEST = "/api/ext/export/communicationEvents/request"

    # Common export endpoints (shared across all export types)
    EXPORT_STATUS = "/api/ext/export/status/{export_id}"
    EXPORT_DOWNLOAD = "/api/ext/export/download/{export_id}"

# Export Status Constants
class ExportStatus:
    """Export status constants"""
    SUBMITTED = "SUBMITTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

# Export Format Constants
class ExportFormat:
    """Export format constants"""
    JSON = "JSON"
    CSV = "CSV"

# Environment Constants
class Environment:
    """Environment constants"""
    STAGING = "staging"
    PRODUCTION = "production"

# Request Headers
class Headers:
    """Request header constants"""
    AUTHORIZATION = "Authorization"
    CONTENT_TYPE = "Content-Type"
    
    # Content types
    APPLICATION_X_WWW_FORM_URLENCODED = "application/x-www-form-urlencoded"

# Time Constants
class TimeConstants:
    """Time-related constants"""
    # Milliseconds in a day
    MS_PER_DAY = 24 * 60 * 60 * 1000
    
    # Milliseconds in 6 months (approximate - 180 days)
    MS_PER_6_MONTHS = 180 * 24 * 60 * 60 * 1000
    
    # Default timeouts
    DEFAULT_TIMEOUT = 30
    DEFAULT_POLLING_INTERVAL = 10

    # Retries when the API answers 503 Service Unavailable (the request was not accepted, so a retry is safe).
    # The wait comes from the Retry-After header, capped at DEFAULT_MAX_RETRY_WAIT; 5 retries of 60 s cover a
    # restart of the export service of a few minutes.
    DEFAULT_MAX_RETRIES_ON_UNAVAILABLE = 5
    DEFAULT_RETRY_WAIT = 60
    DEFAULT_MAX_RETRY_WAIT = 120
    
    # Token refresh buffer (5 minutes)
    TOKEN_REFRESH_BUFFER = 300

# File Constants
class FileConstants:
    """File-related constants"""
    # File extensions
    JSON_EXTENSION = ".json"
    CSV_EXTENSION = ".csv"
    
    # Default file patterns
    DEFAULT_METADATA_FILENAME = "export_metadata.json"
    
    # Output directory structure
    OUTPUT_BASE_DIR = "output"
    SURVEY_EXPORTS_DIR = "survey_exports"



# Error Messages
class ErrorMessages:
    """Error message constants"""
    # Authentication errors
    MISSING_CREDENTIALS = "VIBRENT_CLIENT_ID and VIBRENT_CLIENT_SECRET environment variables must be set"
    INVALID_ENVIRONMENT = "Invalid environment: {environment}"
    AUTHENTICATION_FAILED = "Authentication failed: {error}"
    
    # API errors
    API_REQUEST_FAILED = "API request failed: {error}"
    
    # Export errors
    NO_SURVEYS_FOUND = "No surveys found"
    EXPORT_REQUEST_FAILED = "Failed to request export for {survey_id}: {error}"
    EXPORT_DOWNLOAD_FAILED = "Failed to download export {export_id}: {error}"
    
    # Configuration errors
    CONFIG_FILE_NOT_FOUND = "Configuration file not found: {file_path}"
    INVALID_CONFIG = "Invalid configuration: {error}"
    
    # File errors
    FILE_WRITE_ERROR = "Failed to write file {file_path}: {error}"

# Success Messages
class SuccessMessages:
    """Success message constants"""
    AUTHENTICATION_SUCCESSFUL = "Authentication successful"
    EXPORT_COMPLETED = "Export completed successfully!"
    METADATA_SAVED = "Export metadata saved to: {file_path}"

# Configuration Keys
class ConfigKeys:
    """Configuration key constants"""
    # Top-level keys
    ENVIRONMENT = "environment"
    AUTH = "auth"
    API = "api"
    EXPORT = "export"
    OUTPUT = "output"
    LOGGING = "logging"
    METADATA = "metadata"

    # Environment keys
    DEFAULT = "default"
    ENVIRONMENTS = "environments"
    BASE_URL = "base_url"
    TOKEN_URL = "token_url"

    # Auth keys
    TIMEOUT = "timeout"
    REFRESH_BUFFER = "refresh_buffer"

    # API keys
    DEBUG_LOGGING = "debug_logging"

    # Export keys
    TYPE = "type"  # NEW: export type selector
    DATE_RANGE = "date_range"
    FORMAT = "format"
    REQUEST = "request"
    MONITORING = "monitoring"

    # Export type-specific sections
    SURVEY = "survey"
    SURVEY_V2 = "survey_v2"
    EHR = "ehr"
    DEVICE = "device"

    # Date range keys
    DEFAULT_DAYS_BACK = "default_days_back"
    ABSOLUTE_START_DATE = "absolute_start_date"
    ABSOLUTE_END_DATE = "absolute_end_date"

    # Request keys
    MAX_SURVEYS = "max_surveys"
    SURVEY_IDS = "survey_ids"
    EXCLUDE_SURVEY_IDS = "exclude_survey_ids"

    # Monitoring keys
    POLLING_INTERVAL = "polling_interval"
    MAX_WAIT_TIME = "max_wait_time"
    CONTINUE_ON_FAILURE = "continue_on_failure"

    # Output keys
    BASE_DIRECTORY = "base_directory"
    SURVEY_EXPORTS_DIR = "survey_exports_dir"
    EHR_EXPORTS_DIR = "ehr_exports_dir"
    DEVICE_EXPORTS_DIR = "device_exports_dir"
    PARTICIPANT_PROFILES_EXPORTS_DIR = "participant_profiles_exports_dir"
    COMMUNICATION_EVENTS_EXPORTS_DIR = "communication_events_exports_dir"
    EXTRACT_FILES = "extract_files"
    REMOVE_ZIP_AFTER_EXTRACT = "remove_zip_after_extract"

    # Metadata keys
    SAVE_METADATA = "save_metadata"
    FILENAME = "filename"
    INCLUDE_SURVEY_DETAILS = "include_survey_details"
    INCLUDE_EXPORT_STATUS = "include_export_status"


# Export Type Constants
class ExportType:
    """Export type identifiers"""
    SURVEY = "survey"
    SURVEY_V2 = "survey_v2"
    BULK_SURVEY = "bulk_survey"
    EHR = "ehr"
    DEVICE = "device"
    PARTICIPANT_PROFILES = "participant_profiles"
    COMMUNICATION_EVENTS = "communication_events" 