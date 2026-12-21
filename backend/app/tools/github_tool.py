"""GitHub REST API retrieval tool (repository metadata, issues/PRs, and search)."""

from typing import Any
from urllib.parse import quote

from app.core.config import Settings
from app.db.base import utc_now
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    GitHubIssueApiPayload,
    GitHubRepoApiPayload,
    GitHubSearchReposApiPayload,
    GitHubToolInput,
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolParameterField,
)
from app.tools.base import RetrievalTool, ToolExecutionContext, truncate_text
from app.tools.http_client import LiveApiHttpClient


class GitHubTool(RetrievalTool[GitHubToolInput]):
    """Retrieve live repository metadata, issues/PRs, or search results from GitHub REST API."""

    name = "github_lookup"
    display_name = "GitHub REST API"
    category = "live_api"
    source_type = "github"
    description = (
        "Fetch real-time GitHub repository statistics, open or closed issues/PRs, "
        "or search public repositories."
    )
    input_model = GitHubToolInput
    parameters = (
        ToolParameterField(
            name="mode",
            type="string",
            required=True,
            description="Operation mode: 'repo', 'issues', or 'search'.",
            default="repo",
            enum_values=["repo", "issues", "search"],
        ),
        ToolParameterField(
            name="repository",
            type="string",
            required=False,
            description=(
                "Target repository slug in 'owner/repo' format (for repo and issues modes)."
            ),
            default="fastapi/fastapi",
        ),
        ToolParameterField(
            name="query",
            type="string",
            required=False,
            description="Search query string when mode='search'.",
            default="langgraph fastapi",
        ),
        ToolParameterField(
            name="state",
            type="string",
            required=False,
            description="Issue state filter when mode='issues'.",
            default="open",
            enum_values=["open", "closed", "all"],
        ),
        ToolParameterField(
            name="limit",
            type="integer",
            required=False,
            description="Maximum items to return (1-20).",
            default=5,
        ),
    )
    example_arguments = {
        "mode": "repo",
        "repository": "fastapi/fastapi",
        "limit": 5,
    }

    def __init__(self, http_client: LiveApiHttpClient) -> None:
        self._http = http_client

    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        if settings.github_token:
            return ToolCredentialStatus(
                required=False,
                configured=True,
                mode="configured",
                env_var="GITHUB_TOKEN",
                detail="Personal access token configured (5,000 req/hr quota).",
            )
        return ToolCredentialStatus(
            required=False,
            configured=True,
            mode="optional_unset",
            env_var="GITHUB_TOKEN",
            detail=(
                "Public mode active (60 req/hr unauthenticated; "
                "set GITHUB_TOKEN for higher limits)."
            ),
        )

    def _build_headers(self, settings: Settings) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        return headers

    async def run(
        self,
        args: GitHubToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        base_url = context.settings.github_api_base_url
        headers = self._build_headers(context.settings)

        if args.mode == "repo":
            assert args.owner and args.repo
            url = f"{base_url}/repos/{quote(args.owner, safe='')}/{quote(args.repo, safe='')}"
            repo: GitHubRepoApiPayload = await self._http.get_json(
                url,
                service_name="GitHub API",
                response_type=GitHubRepoApiPayload,
                headers=headers,
                not_found_message=f"GitHub repository '{args.repository}' was not found.",
            )
            return self._format_repo_result(repo, authenticated=bool(context.settings.github_token))

        if args.mode == "issues":
            assert args.owner and args.repo
            url = (
                f"{base_url}/repos/{quote(args.owner, safe='')}/{quote(args.repo, safe='')}/issues"
            )
            issues: list[GitHubIssueApiPayload] = await self._http.get_json(
                url,
                service_name="GitHub API",
                response_type=list[GitHubIssueApiPayload],
                params={"state": args.state, "per_page": args.limit},
                headers=headers,
                not_found_message=f"GitHub repository '{args.repository}' was not found.",
            )
            return self._format_issues_result(
                args.repository or f"{args.owner}/{args.repo}",
                args.state,
                issues,
                authenticated=bool(context.settings.github_token),
            )

        assert args.query
        url = f"{base_url}/search/repositories"
        search_res: GitHubSearchReposApiPayload = await self._http.get_json(
            url,
            service_name="GitHub API",
            response_type=GitHubSearchReposApiPayload,
            params={"q": args.query, "sort": "stars", "order": "desc", "per_page": args.limit},
            headers=headers,
        )
        return self._format_search_result(
            args.query,
            search_res,
            authenticated=bool(context.settings.github_token),
        )

    def _format_repo_result(
        self,
        repo: GitHubRepoApiPayload,
        *,
        authenticated: bool,
    ) -> ToolExecutionResult:
        data: dict[str, Any] = {
            "mode": "repo",
            "full_name": repo.full_name,
            "description": repo.description,
            "html_url": repo.html_url,
            "homepage": repo.homepage,
            "language": repo.language,
            "stars": repo.stargazers_count,
            "forks": repo.forks_count,
            "open_issues": repo.open_issues_count,
            "default_branch": repo.default_branch,
            "license": repo.license.spdx_id or repo.license.name if repo.license else None,
            "topics": repo.topics[:8],
            "archived": repo.archived,
            "updated_at": repo.updated_at,
        }
        lang_part = f" · Primary language: {repo.language}" if repo.language else ""
        summary = (
            f"GitHub repository {repo.full_name} has {repo.stargazers_count:,} stars, "
            f"{repo.forks_count:,} forks, and {repo.open_issues_count:,} open issues{lang_part}."
        )
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"GitHub: {repo.full_name}",
                url=repo.html_url,
                snippet=truncate_text(
                    repo.description
                    or f"Stars: {repo.stargazers_count:,} | Forks: {repo.forks_count:,}"
                ),
                metadata={
                    "stars": repo.stargazers_count,
                    "forks": repo.forks_count,
                    "open_issues": repo.open_issues_count,
                    "language": repo.language,
                },
            )
        ]
        return self.make_result(
            summary=summary,
            data=data,
            citations=citations,
            metadata={"authenticated": authenticated, "retrieved_at": utc_now().isoformat()},
        )

    def _format_issues_result(
        self,
        repository: str,
        state: str,
        issues: list[GitHubIssueApiPayload],
        *,
        authenticated: bool,
    ) -> ToolExecutionResult:
        formatted_items = [
            {
                "number": item.number,
                "title": item.title,
                "state": item.state,
                "kind": "pull_request" if item.pull_request is not None else "issue",
                "author": item.user.login if item.user else None,
                "comments": item.comments,
                "labels": [label.name for label in item.labels[:5]],
                "html_url": item.html_url,
                "updated_at": item.updated_at,
            }
            for item in issues
        ]
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"{repository} #{item.number}: {item.title}"[:250],
                url=item.html_url,
                snippet=truncate_text(
                    item.body or f"State: {item.state} | Comments: {item.comments}"
                ),
                metadata={
                    "number": item.number,
                    "state": item.state,
                    "kind": "pull_request" if item.pull_request is not None else "issue",
                },
            )
            for item in issues[:5]
        ]
        summary = (
            f"Fetched {len(formatted_items)} {state} issue/PR item(s) for {repository}."
            if formatted_items
            else f"No {state} issues or pull requests returned for {repository}."
        )
        return self.make_result(
            summary=summary,
            data={
                "mode": "issues",
                "repository": repository,
                "state": state,
                "items": formatted_items,
            },
            citations=citations,
            metadata={"authenticated": authenticated},
        )

    def _format_search_result(
        self,
        query: str,
        payload: GitHubSearchReposApiPayload,
        *,
        authenticated: bool,
    ) -> ToolExecutionResult:
        formatted_items = [
            {
                "full_name": repo.full_name,
                "description": repo.description,
                "stars": repo.stargazers_count,
                "forks": repo.forks_count,
                "language": repo.language,
                "html_url": repo.html_url,
                "updated_at": repo.updated_at,
            }
            for repo in payload.items
        ]
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"GitHub: {repo.full_name} ({repo.stargazers_count:,}★)",
                url=repo.html_url,
                snippet=truncate_text(repo.description or f"Language: {repo.language or 'n/a'}"),
                metadata={"stars": repo.stargazers_count, "language": repo.language},
            )
            for repo in payload.items[:5]
        ]
        summary = (
            f"Found {payload.total_count:,} GitHub repositories matching '{query}' "
            f"(showing top {len(formatted_items)} by stars)."
        )
        return self.make_result(
            summary=summary,
            data={
                "mode": "search",
                "query": query,
                "total_count": payload.total_count,
                "items": formatted_items,
            },
            citations=citations,
            metadata={"authenticated": authenticated},
        )
