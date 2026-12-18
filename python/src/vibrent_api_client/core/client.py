"""
Main API client for Vibrent Health APIs
"""

import json
import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .auth import AuthenticationManager, VibrentHealthAPIError
from .config import ConfigManager
from .constants import APIEndpoints, ErrorMessages, Headers, TimeConstants
from ..models import (
    Survey,
    ExportRequest,
    BulkSurveyExportRequest,
    ExportStatus,
    WideFormatReportRequest,
    EHRExportRequest,
    EHRMultiExportRequest,
    DeviceDataExportRequest,
    ParticipantProfilesExportRequest,
    CommunicationEventsExportRequest,
    Participant
)
from ..utils.helpers import safe_from_dict


class VibrentHealthAPIClient:
    """Main client for interacting with Vibrent Health APIs"""

    def __init__(self, config_manager: ConfigManager, environment: str = None):
        self.config_manager = config_manager
        self.environment = environment or config_manager.get("environment.default")
        self.auth_manager = AuthenticationManager(config_manager, self.environment)
        self.logger = logging.getLogger(__name__)

        # Get environment configuration
        env_config = self.config_manager.get_environment_config(self.environment)
        self.base_url = env_config.get("base_url")

        if not self.base_url:
            raise VibrentHealthAPIError(
                ErrorMessages.INVALID_ENVIRONMENT.format(environment=self.environment)
            )

        # Get API configuration
        api_config = self.config_manager.get("api")
        self.timeout = api_config.get("timeout", TimeConstants.DEFAULT_TIMEOUT)
        self.debug_logging = api_config.get("debug_logging", False)
        self.max_retries_on_unavailable = int(
            api_config.get("max_retries_on_unavailable", TimeConstants.DEFAULT_MAX_RETRIES_ON_UNAVAILABLE))
        self.max_retry_wait = int(api_config.get("max_retry_wait", TimeConstants.DEFAULT_MAX_RETRY_WAIT))
        # Replaced in tests so they don't sleep
        self._sleep = time.sleep

    def _retry_wait_seconds(self, response: requests.Response) -> int:
        """
        Seconds to wait before retrying a 503, from the Retry-After header (seconds or an HTTP date).
        Falls back to DEFAULT_RETRY_WAIT when the header is missing or invalid, and never exceeds max_retry_wait.
        """
        value = (response.headers.get("Retry-After") or "").strip()
        wait = TimeConstants.DEFAULT_RETRY_WAIT
        if value.isdigit():
            wait = int(value)
        elif value:
            try:
                retry_at = parsedate_to_datetime(value)
                wait = max(0, int((retry_at - datetime.now(timezone.utc)).total_seconds()))
            except (TypeError, ValueError):
                pass
        return min(wait, self.max_retry_wait)

    def _log_request_debug(self, method: str, url: str, headers: Dict, body: Optional[Any] = None):
        """Log HTTP request details for debugging"""
        if not self.debug_logging:
            return

        self.logger.debug("=" * 80)
        self.logger.debug(f"HTTP REQUEST: {method} {url}")
        self.logger.debug("-" * 80)
        self.logger.debug(f"Headers: {json.dumps(headers, indent=2)}")

        if body is not None:
            if isinstance(body, dict):
                self.logger.debug(f"Body: {json.dumps(body, indent=2)}")
            else:
                self.logger.debug(f"Body: {str(body)}")
        else:
            self.logger.debug("Body: None")
        self.logger.debug("=" * 80)

    def _log_response_debug(self, response: requests.Response, error: bool = False):
        """Log HTTP response details for debugging"""
        if not self.debug_logging:
            return

        self.logger.debug("=" * 80)
        if error:
            self.logger.debug(f"HTTP RESPONSE (ERROR): {response.status_code if response else 'No Response'}")
        else:
            self.logger.debug(f"HTTP RESPONSE: {response.status_code}")
        self.logger.debug("-" * 80)

        if response is not None:
            self.logger.debug(f"Headers: {json.dumps(dict(response.headers), indent=2)}")

            try:
                # Try to parse as JSON for better formatting
                content = response.json()
                self.logger.debug(f"Body: {json.dumps(content, indent=2)}")
            except Exception:
                # If not JSON, log as text (truncate if too long)
                content = response.text
                if len(content) > 10000:
                    self.logger.debug(f"Body (truncated): {content[:10000]}... ({len(content)} total chars)")
                else:
                    self.logger.debug(f"Body: {content}")
        else:
            self.logger.debug("Body: No response received")

        self.logger.debug("=" * 80)

    def _make_request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        """
        Make an authenticated request to the API.

        A 503 Service Unavailable means the API did not accept the request (for example while the export
        service restarts), so it is retried after the Retry-After wait, up to max_retries_on_unavailable times.
        No other error is retried: after a 500 or a timeout the request may already have been processed.
        """
        url = f"{self.base_url}{endpoint}"
        headers = kwargs.get("headers", {})
        kwargs["headers"] = headers
        request_body = kwargs.get("json") or kwargs.get("data")

        try:
            for attempt in range(self.max_retries_on_unavailable + 1):
                # Fetch the token on every attempt: a long Retry-After wait can outlast it
                headers[Headers.AUTHORIZATION] = f"Bearer {self.auth_manager.get_valid_token()}"

                # Log request details if debug logging is enabled
                self._log_request_debug(method, url, headers, request_body)

                response = requests.request(method, url, timeout=self.timeout, **kwargs)

                # Log successful response
                self._log_response_debug(response, error=False)

                if response.status_code == 503 and attempt < self.max_retries_on_unavailable:
                    wait = self._retry_wait_seconds(response)
                    self.logger.warning(
                        f"Service temporarily unavailable (503) for {method} {endpoint}; "
                        f"retry {attempt + 1}/{self.max_retries_on_unavailable} in {wait}s"
                    )
                    self._sleep(wait)
                    continue

                response.raise_for_status()
                return response
        except requests.RequestException as e:
            # Log error response
            if hasattr(e, 'response') and e.response is not None:
                self._log_response_debug(e.response, error=True)

            error_content = ""
            if e.response is not None:
                try:
                    error_content = e.response.text
                except Exception:
                    pass
            raise VibrentHealthAPIError(
                ErrorMessages.API_REQUEST_FAILED.format(error=f"{str(e)}; Response content: {error_content}")
            )

    def get_surveys(
        self,
        date_from: Optional[int] = None,
        date_to: Optional[int] = None,
    ) -> List[Survey]:
        """
        Get list of available surveys (forms).

        Args:
            date_from: Optional start of date range filter in epoch milliseconds.
                       When both date_from and date_to are provided, the API returns
                       only forms that have responses within the specified window.
            date_to:   Optional end of date range filter in epoch milliseconds.

        Returns:
            List of Survey objects
        """
        self.logger.info("Fetching surveys")

        endpoint = APIEndpoints.SURVEYS
        params: Dict[str, Any] = {}
        if date_from is not None and date_to is not None:
            params["dateFrom"] = date_from
            params["dateTo"] = date_to
            self.logger.info(
                f"Applying date range filter: dateFrom={date_from}, dateTo={date_to}"
            )

        response = self._make_request("GET", endpoint, params=params)

        surveys_data = response.json()
        surveys = []
        for i, survey_data in enumerate(surveys_data):
            try:
                survey = safe_from_dict(Survey, survey_data, self.logger)
                surveys.append(survey)
            except Exception as e:
                self.logger.warning(f"Failed to create Survey object from data at index {i}: {e}")
                self.logger.debug(f"Survey data: {survey_data}")
                continue

        self.logger.info(f"Total surveys associated with this study: {len(surveys)}")
        return surveys

    def request_survey_export(self, survey_id: int, export_request: ExportRequest) -> str:
        """Request export for a specific survey (V1 API)"""
        response = self._make_request(
            "POST",
            APIEndpoints.EXPORT_REQUEST.format(survey_id=survey_id),
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        return export_id

    def request_survey_v2_export(self, survey_id: int, export_request: WideFormatReportRequest) -> str:
        """
        Request export for a specific survey using V2 API with wide format support.

        The V2 API provides additional features:
        - Wide format reporting with data dictionary
        - PII removal options
        - Custom choice value formats
        - User type filtering (real, test, or all users)
        - Completed vs all responses

        Args:
            survey_id: The survey platform form ID
            export_request: WideFormatReportRequest with V2 options

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Example:
            >>> request = WideFormatReportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     fileType="CSV",
            ...     removePII=True,
            ...     completedOnly=True
            ... )
            >>> export_id = client.request_survey_v2_export(1234, request)
        """
        self.logger.info(f"Requesting Survey V2 export for survey {survey_id}")
        self.logger.debug(f"V2 Export options: fileType={export_request.fileType}, "
                         f"removePII={export_request.removePII}, "
                         f"completedOnly={export_request.completedOnly}, "
                         f"userType={export_request.userType}")

        response = self._make_request(
            "POST",
            APIEndpoints.EXPORT_REQUEST_V2.format(survey_id=survey_id),
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Survey V2 export requested successfully: {export_id}")
        return export_id

    def request_bulk_survey_export(self, export_request: BulkSurveyExportRequest) -> str:
        """
        Request bulk survey export for multiple surveys in a single API call.

        This API endpoint allows you to export survey response data for multiple surveys
        (or all surveys) in a single batch request, rather than requesting exports
        one-by-one per survey.

        Args:
            export_request: BulkSurveyExportRequest with survey selection and options

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Note:
            - allSurveys=True: exports all surveys for the authenticated program
            - allSurveys=False with surveyIds: exports only the specified surveys

        Example:
            >>> # Export all surveys in a date range
            >>> request = BulkSurveyExportRequest(
            ...     dateFrom=1716019200000,
            ...     dateTo=1716105600000,
            ...     format="JSON",
            ...     allSurveys=True
            ... )
            >>> export_id = client.request_bulk_survey_export(request)
            >>>
            >>> # Export specific surveys
            >>> request = BulkSurveyExportRequest(
            ...     dateFrom=1716019200000,
            ...     dateTo=1716105600000,
            ...     format="JSON",
            ...     allSurveys=False,
            ...     surveyIds=[101, 202, 303]
            ... )
            >>> export_id = client.request_bulk_survey_export(request)
        """
        survey_count = "all surveys" if export_request.allSurveys else f"{len(export_request.surveyIds) if export_request.surveyIds else 0} survey(s)"
        self.logger.info(f"Requesting bulk survey export for {survey_count}")

        if export_request.allSurveys:
            self.logger.debug("Exporting all surveys for the program")
        elif export_request.surveyIds:
            self.logger.debug(f"Survey IDs: {export_request.surveyIds[:10]}{'...' if len(export_request.surveyIds) > 10 else ''}")
        else:
            self.logger.debug("No survey IDs specified and allSurveys is False")

        if export_request.dateFrom and export_request.dateTo:
            self.logger.debug(f"Date range: {export_request.dateFrom} to {export_request.dateTo}")

        self.logger.debug(f"Format: {export_request.format}, removePII: {export_request.removePII}, includeLabels: {export_request.includeLabels}")

        response = self._make_request(
            "POST",
            APIEndpoints.BULK_SURVEY_EXPORT_REQUEST,
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Bulk survey export requested successfully: {export_id}")
        return export_id

    def request_ehr_export(self, participant_id: int, export_request: EHRExportRequest) -> str:
        """
        Request EHR data export for a specific participant.

        This API endpoint allows you to export Electronic Health Record (EHR) data
        for individual participants within a specified date range.

        Args:
            participant_id: The participant's unique identifier
            export_request: EHRExportRequest with date range

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Example:
            >>> request = EHRExportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000
            ... )
            >>> export_id = client.request_ehr_export(12345, request)
        """
        self.logger.info(f"Requesting EHR export for participant {participant_id}")
        self.logger.debug(f"Date range: {export_request.dateFrom} to {export_request.dateTo}")

        response = self._make_request(
            "POST",
            APIEndpoints.EHR_EXPORT_REQUEST.format(participant_id=participant_id),
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"EHR export requested successfully: {export_id}")
        return export_id

    def request_multi_ehr_export(self, export_request: EHRMultiExportRequest) -> str:
        """
        Request EHR data export for multiple participants.

        This API endpoint allows you to export Electronic Health Record (EHR) data
        for multiple participants in a single batch request within a specified date range.

        Args:
            export_request: EHRMultiExportRequest with participant IDs, date range, and manifestOnly flag

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Note:
            - participantIds null/empty: exports EHR data for ALL participants in the program
            - participantIds with values: exports EHR data for specified participants only
            - participantIds are integers (Long in server DTO), unlike Comms/Profiles which use strings

        Example:
            >>> # Export EHR data for specific participants in date range
            >>> request = EHRMultiExportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     participantIds=[12345, 67890, 11111],
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_multi_ehr_export(request)
            >>>
            >>> # Export EHR data for all participants
            >>> request = EHRMultiExportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     participantIds=None,
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_multi_ehr_export(request)
        """
        participant_count = len(export_request.participantIds) if export_request.participantIds else "all"
        self.logger.info(f"Requesting multi-participant EHR export for {participant_count} participant(s)")

        if export_request.participantIds:
            self.logger.debug(f"Participant IDs: {export_request.participantIds[:10]}{'...' if len(export_request.participantIds) > 10 else ''}")
        else:
            self.logger.debug("Exporting EHR data for all participants in the program")

        self.logger.debug(f"Date range: {export_request.dateFrom} to {export_request.dateTo}")
        self.logger.debug(f"Manifest only: {export_request.manifestOnly}")

        response = self._make_request(
            "POST",
            APIEndpoints.EHR_MULTI_EXPORT_REQUEST,
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Multi-participant EHR export requested successfully: {export_id}")
        return export_id

    def request_device_export(self, participant_id: int, export_request: DeviceDataExportRequest) -> str:
        """
        Request device data export for a specific participant.

        This API endpoint allows you to export device data (Fitbit, Garmin, Apple HealthKit)
        for individual participants with optional filtering by device type, data type, and date range.

        Args:
            participant_id: The participant's unique identifier
            export_request: DeviceDataExportRequest with filters

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Example:
            >>> request = DeviceDataExportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     deviceTypes=["FITBIT", "GARMIN"],
            ...     dataTypes=["SLEEP", "HEART_RATE"],
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_device_export(12345, request)
        """
        self.logger.info(f"Requesting device data export for participant {participant_id}")
        self.logger.debug(
            f"Filters - Date range: {export_request.dateFrom} to {export_request.dateTo}, "
            f"Device types: {export_request.deviceTypes}, "
            f"Data types: {export_request.dataTypes}, "
            f"Manifest only: {export_request.manifestOnly}"
        )

        response = self._make_request(
            "POST",
            APIEndpoints.DEVICE_EXPORT_REQUEST.format(participant_id=participant_id),
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Device data export requested successfully: {export_id}")
        return export_id

    def request_multi_device_export(self, export_request: DeviceDataExportRequest) -> str:
        """
        Request device data export for multiple participants.

        Args:
            export_request: DeviceDataExportRequest with participant IDs and filters

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Note:
            - participantIds null/empty: exports device data for ALL participants in the program
            - participantIds with values: exports device data for specified participants only
            - participantIds are integers (Long in server DTO)

        Example:
            >>> request = DeviceDataExportRequest(
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     participantIds=[12345, 67890],
            ...     deviceTypes=["FITBIT"],
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_multi_device_export(request)
        """
        participant_count = len(export_request.participantIds) if export_request.participantIds else "all"
        self.logger.info(f"Requesting multi-participant device data export for {participant_count} participant(s)")

        if export_request.participantIds:
            self.logger.debug(f"Participant IDs: {export_request.participantIds[:10]}{'...' if len(export_request.participantIds) > 10 else ''}")
        else:
            self.logger.debug("Exporting device data for all participants in the program")

        self.logger.debug(
            f"Filters - Date range: {export_request.dateFrom} to {export_request.dateTo}, "
            f"Device types: {export_request.deviceTypes}, "
            f"Data types: {export_request.dataTypes}, "
            f"Manifest only: {export_request.manifestOnly}"
        )

        response = self._make_request(
            "POST",
            APIEndpoints.DEVICE_MULTI_EXPORT_REQUEST,
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Multi-participant device data export requested successfully: {export_id}")
        return export_id

    def request_participant_profiles_export(self, export_request: ParticipantProfilesExportRequest) -> str:
        """
        Request participant profiles (user properties) export.

        This API endpoint exports participant profile/user property data. Unlike other
        export endpoints, this is a batch export that can export multiple participants
        in a single request.

        Args:
            export_request: ParticipantProfilesExportRequest with participant IDs

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Note:
            - participantIds null/empty: exports ALL participants in the authenticated program
            - participantIds with values: exports only specified participants
            - participantIds must be strings per API contract
            - dateFrom/dateTo optional; if provided, must be valid epoch millis and dateFrom <= dateTo

        Example:
            >>> # Export specific participants
            >>> request = ParticipantProfilesExportRequest(
            ...     participantIds=["12345", "67890", "11111"]
            ... )
            >>> export_id = client.request_participant_profiles_export(request)
            >>>
            >>> # Export all participants
            >>> request = ParticipantProfilesExportRequest(participantIds=None)
            >>> export_id = client.request_participant_profiles_export(request)
        """
        participant_count = len(export_request.participantIds) if export_request.participantIds else "all"
        self.logger.info(f"Requesting participant profiles export for {participant_count} participant(s)")

        if export_request.participantIds:
            self.logger.debug(f"Participant IDs: {export_request.participantIds[:10]}{'...' if len(export_request.participantIds) > 10 else ''}")
        else:
            self.logger.debug("Exporting all participants in the program")

        response = self._make_request(
            "POST",
            APIEndpoints.PARTICIPANT_PROFILES_EXPORT_REQUEST,
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Participant profiles export requested successfully: {export_id}")
        return export_id

    def request_communication_events_export(self, export_request: CommunicationEventsExportRequest) -> str:
        """
        Request communication events export.

        This API endpoint exports communication events (email, SMS) for participants
        within a specified date range. Unlike other export endpoints, this is a batch
        export that can export multiple participants in a single request.

        Args:
            export_request: CommunicationEventsExportRequest with filters

        Returns:
            Export ID string to track the export status

        Raises:
            VibrentHealthAPIError: If API call fails

        Note:
            - participantIds null/empty: exports events for ALL participants in the program
            - participantIds with values: exports events for specified participants only
            - dateFrom/dateTo optional: defaults to dateFrom=0, dateTo=current time if omitted
            - eventSources empty/null: export from all sources (ITERABLE, SES, TWILIO)
            - eventTypes empty/null: export all event types
            - participantIds must be strings per API contract

        Example:
            >>> # Export email events for specific participants in date range
            >>> request = CommunicationEventsExportRequest(
            ...     participantIds=["12345", "67890"],
            ...     dateFrom=1704067200000,
            ...     dateTo=1706745600000,
            ...     eventSources=["ITERABLE", "SES"],
            ...     eventTypes=["EMAIL_SENT", "EMAIL_DELIVERY", "EMAIL_OPEN"],
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_communication_events_export(request)
            >>>
            >>> # Export all events for all participants
            >>> request = CommunicationEventsExportRequest(
            ...     participantIds=None,
            ...     dateFrom=None,
            ...     dateTo=None,
            ...     manifestOnly=False
            ... )
            >>> export_id = client.request_communication_events_export(request)
        """
        participant_count = len(export_request.participantIds) if export_request.participantIds else "all"
        self.logger.info(f"Requesting communication events export for {participant_count} participant(s)")

        if export_request.participantIds:
            self.logger.debug(f"Participant IDs: {export_request.participantIds[:10]}{'...' if len(export_request.participantIds) > 10 else ''}")
        else:
            self.logger.debug("Exporting events for all participants in the program")

        if export_request.dateFrom and export_request.dateTo:
            self.logger.debug(f"Date range: {export_request.dateFrom} to {export_request.dateTo}")
        else:
            self.logger.debug("No date range specified - will use API defaults")

        if export_request.eventSources:
            self.logger.debug(f"Event sources filter: {export_request.eventSources}")
        if export_request.eventTypes:
            self.logger.debug(f"Event types filter: {export_request.eventTypes}")

        self.logger.debug(f"Manifest only: {export_request.manifestOnly}")

        response = self._make_request(
            "POST",
            APIEndpoints.COMMUNICATION_EVENTS_EXPORT_REQUEST,
            json=export_request.to_dict()
        )

        export_data = response.json()
        export_id = export_data["exportId"]

        self.logger.info(f"Communication events export requested successfully: {export_id}")
        return export_id

    def get_export_status(self, export_id: str) -> ExportStatus:
        """Get status of an export request"""
        response = self._make_request("GET", APIEndpoints.EXPORT_STATUS.format(export_id=export_id))
        status_data = response.json()
        return safe_from_dict(ExportStatus, status_data, self.logger)

    def download_export(self, export_id: str, output_path: Path) -> Path:
        token = self.auth_manager.get_valid_token()
        url = f"{self.base_url}{APIEndpoints.EXPORT_DOWNLOAD.format(export_id=export_id)}"
        headers = {Headers.AUTHORIZATION: f"Bearer {token}"}

        try:
            with requests.get(url, headers=headers, stream=True, timeout=(self.timeout, 300)) as response:
                response.raise_for_status()

                filename = f"export_{export_id}.zip"
                content_disposition = response.headers.get("Content-Disposition")
                if content_disposition and "filename=" in content_disposition:
                    filename = export_id + '_' + content_disposition.split("filename=")[1].strip('"')

                file_path = output_path / filename
                downloaded = 0
                chunk_size = 8 * 1024 * 1024

                with open(file_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        f.write(chunk)
                        downloaded += len(chunk)
                        self.logger.info(f"Download progress: {downloaded / (1024 * 1024):.1f} MB")

                self.logger.info(f"Download complete: {downloaded / (1024 * 1024):.1f} MB total")
                return file_path

        except requests.RequestException as e:
            error_content = ""
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_content = e.response.text
                except Exception:
                    pass
            raise VibrentHealthAPIError(
                ErrorMessages.API_REQUEST_FAILED.format(error=f"{str(e)}; Response content: {error_content}")
            )
