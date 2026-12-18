# Vibrent Health API Client

A reference implementation for accessing Vibrent Health APIs with comprehensive configuration support.

Vibrent Health maintains this repository to provide a demonstration implementation on the use of the Vibrent Health system integration. We expect that partners and users of this system may modify and maintain the use of this code in concordance with their own institution's policies.

## Quick Start

### Python Implementation

1. **Set environment variables**:
   ```bash
   export VIBRENT_CLIENT_ID="your_client_id"
   export VIBRENT_CLIENT_SECRET="your_client_secret"
   export VIBRENT_ENVIRONMENT="staging"  # or "production"
   ```

2. **Configure the client** (required):
   The client will automatically create a default configuration file at `shared/config/vibrent_config.yaml` if none exists. You must customize this file to:
   - Replace placeholder URLs with your actual Vibrent Health API URLs
   - Set date ranges (relative or absolute)
   - Filter specific surveys
   - Configure logging options
   - Set export parameters
   
   See [CONFIGURATION.md](CONFIGURATION.md) for detailed configuration options.

3. **Setup and run**:
   ```bash
   # Option 1: Setup and run in one command (recommended)
   ./run_python_client.sh
   
   # Option 2: Setup only
   ./run_python_client.sh --setup
   
   # Option 3: Run only (if already set up)
   ./run_python_client.sh --run
   
   # Option 4: Manual setup and run
   cd python
   pip install -r requirements.txt
   python run_export_new.py
   ```


## Key Features

- **Flexible Date Ranges**: Support for both relative (days back) and absolute date ranges
- **Automatic Date Range Splitting**: Large date ranges (>6 months) are automatically split into smaller chunks for better API performance
- **Survey Filtering**: Export specific surveys by ID, exclude specific surveys, or limit the number of surveys processed
- **File Merging**: Multiple export files for the same survey are automatically merged into a single file
- **Organized Output Structure**: Hierarchical output directories with clear file naming conventions
- **Environment Configuration**: All API endpoints and authentication URLs are configurable
- **Error Handling**: Configurable error reporting
- **Automatic Retry on Temporary Unavailability**: Requests answered with `503 Service Unavailable` are retried after the `Retry-After` wait, so a batch of exports carries on through a short outage (see [Temporary Unavailability (503) and Retries](#temporary-unavailability-503-and-retries))
- **Metadata Export**: Detailed export metadata with survey and status information
- **UTC Timezone Support**: All timestamps use UTC for consistent behavior across different timezones

## Usage as Python Module

```python
import sys
sys.path.append('src')

from vibrent_api_client.core.config import ConfigManager
from vibrent_api_client.core.exporter import SurveyDataExporter

# Load configuration
config_manager = ConfigManager()

# Initialize exporter with configuration
exporter = SurveyDataExporter(config_manager=config_manager, environment="staging")

# Run export (uses configuration for date range and survey filtering)
exporter.run_export()
```

## Configuration

The client uses a YAML-based configuration system that allows you to customize all aspects of the export process. Key configuration options include:

- **Date Ranges**: Relative (`default_days_back: 30`) or absolute (`absolute_start_date: "2024-01-01"`)
- **Survey Filtering**: 
  - Include specific surveys: `survey_ids: [123, 456, 789]`
  - Exclude specific surveys: `exclude_survey_ids: [999, 888, 777]`
  - Limit total surveys: `max_surveys: 10`
- **Export Options**: Format, monitoring intervals

See [CONFIGURATION.md](CONFIGURATION.md) for complete documentation.

## Temporary Unavailability (503) and Retries

The export APIs answer `503 Service Unavailable` with a `Retry-After` header (in seconds, currently 60) when the export service is briefly unavailable, for example during a restart of a few minutes. A 503 means the request was **not accepted**: no export was created, so sending the same request again is safe.

The client handles this automatically, in both the Python and Java implementations:

- A 503 is retried after the `Retry-After` wait, up to 5 times by default (about 5 minutes in total). A batch pauses during the outage and then carries on, instead of recording each request as failed.
- Each wait is capped at 120 seconds. If the header is missing or invalid, the client waits 60 seconds.
- Other errors (for example `500 Internal Server Error`) and timeouts are **not** retried, because the request may already have been processed and a retry could create a duplicate export.
- If the service is still unavailable after all retries, the request is recorded as failed with the 503 message, and you can send it again later.

The retries are logged as `Service temporarily unavailable (503) for ...; retry 1/5 in 60s`.

### Upgrading

1. Update your copy of this repository to the latest version (for example `git pull`).
2. Java only: rebuild the JAR (`./run_java_client.sh --build`, or `mvn clean package` in `java/`). Running the script without `--build` keeps using an existing, older JAR.

No configuration change is needed: an existing `vibrent_config.yaml` without the new settings uses the defaults. To change them, add these to the `api` section (see [CONFIGURATION.md](CONFIGURATION.md)):

```yaml
api:
  timeout: 30
  max_retries_on_unavailable: 5   # 0 turns the retries off
  max_retry_wait: 120             # longest wait in seconds, whatever Retry-After says
```

### If you use your own client

If you call the export APIs from your own code rather than this reference client, handle 503 the same way:

- On `503`, wait for the number of seconds in `Retry-After`, then send the same request again. Limit the number of retries.
- Do not automatically retry a `500` or a request that timed out: the export may already have been created.
- Use a request timeout of at least 30 seconds.

## Environment Variables

- `VIBRENT_CLIENT_ID`: Your Vibrent Health client ID
- `VIBRENT_CLIENT_SECRET`: Your Vibrent Health client secret
- `VIBRENT_ENVIRONMENT`: Environment to use ("staging", "production")

**Note**: The `VIBRENT_EXPORT_DAYS` environment variable is deprecated. Use the configuration file instead.

## License

This project is licensed under the MIT License with additional disclaimers. See [LICENSE](LICENSE) file for complete terms and conditions.

## Support and Issues

- **No Technical Support**: Vibrent Health does not provide technical support for this reference implementation
- **Issue Reporting**: Report bugs or issues to info@vibrenthealth.com for review
- **No Updates**: This reference implementation is not actively maintained or updated
- **Use at Your Own Risk**: Users are responsible for their own implementation, testing, and deployment 

---

## Structure

This repository is organized to support multiple language implementations:

- `python/` – Python reference implementation (see `python/README.md`)
- `javascript/` – (planned) JavaScript/Node.js implementation

Each language implementation writes its output to its own subfolder (e.g., `python/output/`).

## Configuration

All implementations share the same configuration files in `shared/config/`:
- `shared/config/vibrent_config.yaml` - Main configuration file
- `shared/config/sample_config.yaml` - Sample configuration template