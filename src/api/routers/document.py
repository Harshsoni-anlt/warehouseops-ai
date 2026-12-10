# SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Document Processing API Router
Provides endpoints for document upload, processing, status, and results
"""

import logging
from functools import wraps
from typing import Dict, Any, List, Optional, Union, Callable, TypeVar
from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Form,
    Depends,
    BackgroundTasks,
)
from fastapi.responses import JSONResponse
import uuid
from datetime import datetime
import os
from pathlib import Path
import asyncio

T = TypeVar('T')

from src.api.agents.document.models.document_models import (
    DocumentUploadResponse,
    DocumentProcessingResponse,
    DocumentResultsResponse,
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentValidationRequest,
    DocumentValidationResponse,
    DocumentProcessingError,
    ProcessingStage,
)
from src.api.agents.document.mcp_document_agent import get_mcp_document_agent
from src.api.agents.document.action_tools import DocumentActionTools
from src.api.utils.log_utils import sanitize_log_data

logger = logging.getLogger(__name__)

# Alias for backward compatibility
_sanitize_log_data = sanitize_log_data


def _parse_json_form_data(json_str: Optional[str], default: Any = None) -> Any:
    """
    Parse JSON string from form data with error handling.
    
    Args:
        json_str: JSON string to parse
        default: Default value if parsing fails
        
    Returns:
        Parsed JSON object or default value
    """
    if not json_str:
        return default
    
    try:
        import json
        return json.loads(json_str)
    except json.JSONDecodeError:
        logger.warning(f"Invalid JSON in form data: {_sanitize_log_data(json_str)}")
        return default


def _handle_endpoint_error(operation: str, error: Exception) -> HTTPException:
    """
    Create standardized HTTPException for endpoint errors.
    
    Args:
        operation: Description of the operation that failed
        error: Exception that occurred
        
    Returns:
        HTTPException with appropriate status code and message
    """
    from src.api.utils.error_handler import sanitize_error_message
    error_msg = sanitize_error_message(error, operation)
    return HTTPException(status_code=500, detail=error_msg)


def _check_result_success(result: Dict[str, Any], operation: str) -> None:
    """
    Check if result indicates success, raise HTTPException if not.
    
    Args:
        result: Result dictionary with 'success' key
        operation: Description of operation for error message
        
    Raises:
        HTTPException: If result indicates failure
    """
    if not result.get("success"):
        status_code = 404 if "not found" in result.get("message", "").lower() else 500
        raise HTTPException(status_code=status_code, detail=result.get("message", f"{operation} failed"))


def _handle_endpoint_errors(operation: str) -> Callable:
    """
    Decorator to handle endpoint errors consistently.
    
    Args:
        operation: Description of the operation for error messages
        
    Returns:
        Decorated function with error handling
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            try:
                return await func(*args, **kwargs)
            except HTTPException:
                raise
            except Exception as e:
                raise _handle_endpoint_error(operation, e)
        return wrapper
    return decorator


async def _update_stage_completion(
    tools: DocumentActionTools,
    document_id: str,
    stage_name: str,
    current_stage: str,
    progress: int,
) -> None:
    """
    Update document status after stage completion.
    
    Args:
        tools: Document action tools instance
        document_id: Document ID
        stage_name: Name of the completed stage (e.g., "preprocessing")
        current_stage: Name of the next stage
        progress: Progress percentage
    """
    # Update database if available
    if tools.use_database and tools.db_service:
        try:
            await tools.db_service.update_processing_stage(
                document_id=document_id,
                stage_name=stage_name,
                status="completed",
            )
            await tools.db_service.update_document_status(
                document_id=document_id,
                status=stage_name,
                processing_stage=stage_name,
            )
        except Exception as db_error:
            logger.warning(f"Failed to update stage completion in database: {db_error}")
    
    # Fallback: update in-memory status
    if document_id in tools.document_statuses:
        tools.document_statuses[document_id]["current_stage"] = current_stage
        tools.document_statuses[document_id]["progress"] = progress
        if "stages" in tools.document_statuses[document_id]:
            for stage in tools.document_statuses[document_id]["stages"]:
                if stage["name"] == stage_name:
                    stage["status"] = "completed"
                    stage["completed_at"] = datetime.now().isoformat()
        tools._save_status_data()


async def _handle_stage_error(
    tools: DocumentActionTools,
    document_id: str,
    stage_name: str,
    error: Exception,
) -> None:
    """
    Handle error during document processing stage.
    
    Args:
        tools: Document action tools instance
        document_id: Document ID
        stage_name: Name of the stage that failed
        error: Exception that occurred
    """
    from src.api.utils.error_handler import sanitize_error_message
    error_msg = sanitize_error_message(error, stage_name)
    logger.error(f"{stage_name} failed for {_sanitize_log_data(document_id)}: {_sanitize_log_data(str(error))}")
    await tools._update_document_status(document_id, "failed", error_msg)


def _convert_status_enum_to_string(status_value: Any) -> str:
    """
    Convert ProcessingStage enum to string for frontend compatibility.
    
    Args:
        status_value: Status value (enum, string, or other)
        
    Returns:
        String representation of status
    """
    if hasattr(status_value, "value"):
        return status_value.value
    elif isinstance(status_value, str):
        return status_value
    elif isinstance(status_value, dict):
        # Tolerate status files written before enums were serialized properly:
        # {"_value_": "completed", "_name_": "COMPLETED", ...}
        return status_value.get("_value_") or str(status_value.get("_name_", "unknown")).lower()
    else:
        return str(status_value)


def _extract_document_metadata(
    tools: DocumentActionTools,
    document_id: str,
) -> tuple:
    """
    Extract filename and document_type from document status.
    
    Args:
        tools: Document action tools instance
        document_id: Document ID
        
    Returns:
        Tuple of (filename, document_type)
    """
    default_filename = f"document_{document_id}.pdf"
    default_document_type = "invoice"
    
    if hasattr(tools, 'document_statuses') and document_id in tools.document_statuses:
        status_info = tools.document_statuses[document_id]
        filename = status_info.get("filename", default_filename)
        document_type = status_info.get("document_type", default_document_type)
        return filename, document_type
    
    return default_filename, default_document_type


async def _execute_processing_stage(
    tools: DocumentActionTools,
    document_id: str,
    stage_number: int,
    stage_name: str,
    next_stage: str,
    progress: int,
    processor_func: callable,
    *args,
    **kwargs,
) -> Any:
    """
    Execute a processing stage with standardized error handling, retry logic, and status updates.
    
    Args:
        tools: Document action tools instance
        document_id: Document ID
        stage_number: Stage number (1-5)
        stage_name: Name of the stage (e.g., "preprocessing")
        next_stage: Name of the next stage
        progress: Progress percentage after this stage
        processor_func: Async function to execute for this stage
        *args: Positional arguments for processor_func
        **kwargs: Keyword arguments for processor_func
        
    Returns:
        Result from processor_func
        
    Raises:
        Exception: Re-raises any exception from processor_func after handling
    """
    logger.info(f"Stage {stage_number}: {stage_name} for {_sanitize_log_data(document_id)}")
    
    # Update stage status to processing in database
    if tools.use_database and tools.db_service:
        try:
            await tools.db_service.update_processing_stage(
                document_id=document_id,
                stage_name=stage_name,
                status="processing",
            )
        except Exception as db_error:
            logger.warning(f"Failed to update stage status in database: {db_error}")
    
    # Execute with retry logic
    from src.api.services.document import retry_with_backoff, RetryConfig
    
    retry_config = RetryConfig(
        max_retries=3,
        initial_delay=1.0,
        max_delay=30.0,
        exponential_base=2.0,
    )
    
    try:
        result = await retry_with_backoff(
            processor_func,
            *args,
            config=retry_config,
            **kwargs,
        )
        await _update_stage_completion(tools, document_id, stage_name, next_stage, progress)
        return result
    except Exception as e:
        await _handle_stage_error(tools, document_id, stage_name, e)
        raise

# Create router
# Extraction caps. A 121-page filing takes minutes to parse in full and the
# LLM only sees the first ~6k characters anyway, so reading further costs time
# without improving the answer.
MAX_PDF_PAGES = 15
MAX_EXTRACT_CHARS = 60_000

router = APIRouter(prefix="/api/v1/document", tags=["document"])


# Global document tools instance - use a class-based singleton
class DocumentToolsSingleton:
    _instance: Optional[DocumentActionTools] = None
    _initialized: bool = False

    @classmethod
    async def get_instance(cls) -> DocumentActionTools:
        """Get or create document action tools instance."""
        if cls._instance is None or not cls._initialized:
            logger.info("Creating new DocumentActionTools instance")
            cls._instance = DocumentActionTools()
            await cls._instance.initialize()
            cls._initialized = True
            logger.info(
                f"DocumentActionTools initialized with {len(cls._instance.document_statuses)} documents"
            )  # Safe: len() returns int, not user input
        else:
            logger.info(
                f"Using existing DocumentActionTools instance with {len(cls._instance.document_statuses)} documents"
            )  # Safe: len() returns int, not user input

        return cls._instance


async def get_document_tools() -> DocumentActionTools:
    """Get or create document action tools instance."""
    return await DocumentToolsSingleton.get_instance()


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    document_type: str = Form(...),
    user_id: str = Form(default="anonymous"),
    metadata: Optional[str] = Form(default=None),
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Upload a document for processing through the extraction pipeline.

    Args:
        file: Document file to upload (PDF, PNG, JPG, JPEG, TIFF, BMP)
        document_type: Type of document (invoice, receipt, BOL, etc.)
        user_id: User ID uploading the document
        metadata: Additional metadata as JSON string
        tools: Document action tools dependency

    Returns:
        DocumentUploadResponse with document ID and processing status
    """
    try:
        logger.info(f"Document upload request: {_sanitize_log_data(file.filename)}, type: {_sanitize_log_data(document_type)}")

        # Validate file type
        allowed_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".bmp"}
        file_extension = os.path.splitext(file.filename)[1].lower()

        if file_extension not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type: {file_extension}. Allowed types: {', '.join(allowed_extensions)}",
            )

        # Create persistent upload directory
        document_id = str(uuid.uuid4())
        uploads_dir = Path("data/uploads")
        uploads_dir.mkdir(parents=True, exist_ok=True)
        
        # Store file in persistent location
        # Sanitize filename to prevent path traversal
        safe_filename = os.path.basename(file.filename).replace("..", "").replace("/", "_").replace("\\", "_")
        persistent_file_path = uploads_dir / f"{document_id}_{safe_filename}"

        # Save uploaded file to persistent location
        with open(str(persistent_file_path), "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        logger.info(f"Document saved to persistent storage: {_sanitize_log_data(str(persistent_file_path))}")

        # Parse metadata
        parsed_metadata = _parse_json_form_data(metadata, {})

        # Start document processing
        result = await tools.upload_document(
            file_path=str(persistent_file_path),
            document_type=document_type,
            document_id=document_id,  # Pass the document ID from router
        )

        logger.info(f"Upload result: {_sanitize_log_data(str(result))}")

        _check_result_success(result, "Document upload")

        # Schedule background processing via job queue
        try:
            from src.api.services.document import get_job_queue
            
            job_queue = await get_job_queue()
            job_id = await job_queue.enqueue_job(
                job_type="process_document",
                job_data={
                    "document_id": document_id,
                    "file_path": str(persistent_file_path),
                    "document_type": document_type,
                    "user_id": user_id,
                    "metadata": parsed_metadata,
                },
                priority=0,
                max_retries=3,
            )
            logger.info(f"Enqueued document processing job: {job_id} for document: {document_id}")
            
            # Also add as background task for immediate processing (fallback if job queue fails)
            background_tasks.add_task(
                process_document_background,
                document_id,
                str(persistent_file_path),
                document_type,
                user_id,
                parsed_metadata,
            )
        except Exception as queue_error:
            logger.warning(f"Job queue not available, using background task only: {queue_error}")
            # Fallback to background task only
            background_tasks.add_task(
                process_document_background,
                document_id,
                str(persistent_file_path),
                document_type,
                user_id,
                parsed_metadata,
            )

        return DocumentUploadResponse(
            document_id=document_id,
            status="uploaded",
            message="Document uploaded successfully and processing started",
            estimated_processing_time=60,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Document upload", e)


@router.get("")
@router.get("/")
async def list_documents(
    status: Optional[str] = None,
    limit: int = 100,
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """List every uploaded document with its current processing state.

    The Documents page had no way to ask "what has been uploaded?" — the only
    reads were status-by-id and results-by-id, and the ids lived in React state.
    So the backend could hold nine processed documents while the page showed an
    empty screen the moment it was reloaded. This is that missing read.
    """
    try:
        items = []
        for doc_id, doc in (tools.document_statuses or {}).items():
            raw_status = doc.get("status")
            status_value = getattr(raw_status, "value", raw_status) or "unknown"

            filename = doc.get("filename") or ""
            # Uploads are stored as "<uuid>_<original name>"; show the original.
            display_name = filename.split("_", 1)[1] if "_" in filename else filename

            results = doc.get("processing_results") or {}
            structured = (results.get("llm_processing") or {}).get("structured_data") or {}
            chars = (results.get("preprocessing") or {}).get("chars")

            items.append(
                {
                    "document_id": doc_id,
                    "filename": display_name or doc_id,
                    "stored_filename": filename,
                    "status": status_value,
                    "progress": doc.get("progress", 0),
                    "current_stage": doc.get("current_stage", ""),
                    "document_type": (
                        structured.get("document_type") or doc.get("document_type") or "unknown"
                    ),
                    "vendor": structured.get("vendor"),
                    "document_date": structured.get("document_date"),
                    "summary": structured.get("summary"),
                    "routing_reason": (results.get("routing") or {}).get("routing_reason"),
                    "character_count": chars,
                    "uploaded_at": doc.get("upload_time") or doc.get("upload_timestamp"),
                    "error_message": doc.get("error_message"),
                    "quality_score": (results.get("validation") or {}).get("overall_score"),
                }
            )

        if status:
            wanted = status.lower()
            items = [i for i in items if str(i["status"]).lower() == wanted]

        items.sort(key=lambda i: str(i.get("uploaded_at") or ""), reverse=True)
        return {"total": len(items), "documents": items[:limit]}

    except Exception as e:
        logger.error(f"Failed to list documents: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to list documents")


@router.delete("/{document_id}")
async def delete_document(
    document_id: str, tools: DocumentActionTools = Depends(get_document_tools)
):
    """Remove a document, its stored file and its processing record.

    Uploads accumulated with no way to remove them, so a demo filled up with
    test files and failed runs from an older pipeline. Deleting through the API
    (rather than editing the status file by hand) also avoids fighting the
    running process, which holds the same records in memory.
    """
    try:
        doc = (tools.document_statuses or {}).get(document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")

        file_path = doc.get("file_path")
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError as file_error:
                logger.warning(f"Could not remove file for {document_id}: {file_error}")

        tools.document_statuses.pop(document_id, None)
        await asyncio.to_thread(tools._save_status_data)

        try:
            if getattr(tools, "use_database", False) and getattr(tools, "db_service", None):
                await tools.db_service.db.execute_command(
                    "DELETE FROM documents WHERE id = $1", str(document_id)
                )
        except Exception as db_error:
            logger.warning(f"Could not remove database row for {document_id}: {db_error}")

        logger.info(f"Deleted document {_sanitize_log_data(document_id)}")
        return {"success": True, "document_id": document_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete document {_sanitize_log_data(document_id)}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete document")


@router.get("/status/{document_id}", response_model=DocumentProcessingResponse)
async def get_document_status(
    document_id: str, tools: DocumentActionTools = Depends(get_document_tools)
):
    """
    Get the processing status of a document.

    Args:
        document_id: Document ID to check status for
        tools: Document action tools dependency

    Returns:
        DocumentProcessingResponse with current status and progress
    """
    try:
        logger.info(f"Getting status for document: {_sanitize_log_data(document_id)}")

        result = await tools.get_document_status(document_id)
        
        # Check if result indicates failure
        if not result.get("success", True):
            raise HTTPException(
                status_code=404 if "not found" in result.get("message", "").lower() else 500,
                detail=result.get("message", "Document status not available")
            )

        # Convert ProcessingStage enum to string for frontend compatibility
        status_value = _convert_status_enum_to_string(result.get("status", "unknown"))
        
        # Ensure stages list exists and is properly formatted
        stages_list = result.get("stages", [])
        if not isinstance(stages_list, list):
            stages_list = []
        
        # Handle estimated_completion - can be timestamp, datetime, or None
        estimated_completion = None
        est_comp = result.get("estimated_completion")
        if est_comp:
            try:
                if isinstance(est_comp, (int, float)):
                    estimated_completion = datetime.fromtimestamp(est_comp)
                elif isinstance(est_comp, datetime):
                    estimated_completion = est_comp
                elif isinstance(est_comp, str):
                    # Try parsing ISO format
                    try:
                        estimated_completion = datetime.fromisoformat(est_comp.replace('Z', '+00:00'))
                    except ValueError:
                        # Try timestamp string
                        estimated_completion = datetime.fromtimestamp(float(est_comp))
            except (ValueError, TypeError, OSError) as e:
                logger.warning(f"Failed to parse estimated_completion: {e}")
                estimated_completion = None
        
        response_data = {
            "document_id": document_id,
            "status": status_value,
            "progress": result.get("progress", 0),
            "current_stage": result.get("current_stage", "Unknown"),
            "stages": [
                {
                    "stage_name": (
                        stage.get("name", "").lower().replace(" ", "_") 
                        if isinstance(stage, dict) 
                        else str(stage).lower().replace(" ", "_")
                    ),
                    "status": (
                        str(stage.get("status", "pending")) 
                        if isinstance(stage, dict) 
                        else str(stage.get("status", "pending") if hasattr(stage, "get") else "pending")
                    ),
                    "started_at": stage.get("started_at") if isinstance(stage, dict) else None,
                    "completed_at": stage.get("completed_at") if isinstance(stage, dict) else None,
                    "processing_time_ms": stage.get("processing_time_ms") if isinstance(stage, dict) else None,
                    "error_message": stage.get("error_message") if isinstance(stage, dict) else None,
                    "metadata": stage.get("metadata", {}) if isinstance(stage, dict) else {},
                }
                for stage in stages_list
            ],
            "estimated_completion": estimated_completion,
        }
        
        # Add error_message to response if status is failed
        if status_value == "failed" and result.get("error_message"):
            response_data["error_message"] = result["error_message"]
        
        return DocumentProcessingResponse(**response_data)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in get_document_status endpoint: {e}", exc_info=True)
        raise _handle_endpoint_error("Status check", e)


@router.get("/results/{document_id}", response_model=DocumentResultsResponse)
async def get_document_results(
    document_id: str, tools: DocumentActionTools = Depends(get_document_tools)
):
    """
    Get the extraction results for a processed document.

    Args:
        document_id: Document ID to get results for
        tools: Document action tools dependency

    Returns:
        DocumentResultsResponse with extraction results and quality scores
    """
    try:
        logger.info(f"Getting results for document: {_sanitize_log_data(document_id)}")

        result = await tools.extract_document_data(document_id)
        _check_result_success(result, "Results retrieval")

        # Get actual filename from document status if available
        filename, document_type = _extract_document_metadata(tools, document_id)
        
        # Ensure extraction_results is a list
        extraction_results = result.get("extracted_data", [])
        if not isinstance(extraction_results, list):
            # Convert dictionary to list if needed
            if isinstance(extraction_results, dict):
                from src.api.agents.document.models.document_models import ExtractionResult
                extraction_results = [
                    ExtractionResult(
                        stage=stage_name,
                        raw_data=stage_data.get("raw_data", {}),
                        processed_data=stage_data.get("processed_data", {}),
                        confidence_score=stage_data.get("confidence_score", 0.0),
                        processing_time_ms=stage_data.get("processing_time_ms", 0),
                        model_used=stage_data.get("model_used", ""),
                        metadata=stage_data.get("metadata", {}),
                    )
                    for stage_name, stage_data in extraction_results.items()
                    if isinstance(stage_data, dict)
                ]
            else:
                extraction_results = []
        
        # Ensure quality_score is a QualityScore object if it's a dict
        quality_score = result.get("quality_score")
        
        # If quality_score is None, try to extract from validation stage in extraction_results
        if not quality_score and isinstance(extraction_results, list):
            for ext_result in extraction_results:
                if hasattr(ext_result, 'stage') and ext_result.stage == 'validation':
                    # Try to extract quality score from processed_data
                    if hasattr(ext_result, 'processed_data') and isinstance(ext_result.processed_data, dict):
                        processed_data = ext_result.processed_data
                        if 'overall_score' in processed_data or 'decision' in processed_data:
                            from src.api.agents.document.models.document_models import QualityScore, QualityDecision
                            try:
                                quality_score = QualityScore(
                                    overall_score=processed_data.get("overall_score", 0.0),
                                    completeness_score=processed_data.get("completeness_score", 0.0),
                                    accuracy_score=processed_data.get("accuracy_score", 0.0),
                                    compliance_score=processed_data.get("compliance_score", 0.0),
                                    quality_score=processed_data.get("quality_score", processed_data.get("overall_score", 0.0)),
                                    decision=QualityDecision(processed_data.get("decision", "REVIEW_REQUIRED")),
                                    reasoning=processed_data.get("reasoning", {}),
                                    issues_found=processed_data.get("issues_found", []),
                                    confidence=processed_data.get("confidence", ext_result.confidence_score if hasattr(ext_result, 'confidence_score') else 0.0),
                                    judge_model=ext_result.model_used if hasattr(ext_result, 'model_used') else "",
                                )
                                logger.info(f"Extracted quality_score from validation stage for document {document_id}")
                                break
                            except Exception as qs_error:
                                logger.warning(f"Failed to create QualityScore from validation stage: {qs_error}")
        
        if quality_score and isinstance(quality_score, dict):
            from src.api.agents.document.models.document_models import QualityScore, QualityDecision
            try:
                quality_score = QualityScore(
                    overall_score=quality_score.get("overall_score", 0.0),
                    completeness_score=quality_score.get("completeness_score", 0.0),
                    accuracy_score=quality_score.get("accuracy_score", 0.0),
                    compliance_score=quality_score.get("compliance_score", 0.0),
                    quality_score=quality_score.get("quality_score", 0.0),
                    decision=QualityDecision(quality_score.get("decision", "REVIEW_REQUIRED")),
                    reasoning=quality_score.get("reasoning", {}),
                    issues_found=quality_score.get("issues_found", []),
                    confidence=quality_score.get("confidence", 0.0),
                    judge_model=quality_score.get("judge_model", ""),
                )
            except Exception as qs_error:
                logger.warning(f"Failed to convert quality_score to QualityScore object: {qs_error}")
                quality_score = None
        
        # Ensure routing_decision is a RoutingDecision object if it's a dict
        routing_decision = result.get("routing_decision")
        
        # If routing_decision is None, try to extract from routing stage in extraction_results
        if not routing_decision and isinstance(extraction_results, list):
            for ext_result in extraction_results:
                if hasattr(ext_result, 'stage') and ext_result.stage == 'routing':
                    # Try to extract routing decision from processed_data
                    if hasattr(ext_result, 'processed_data') and isinstance(ext_result.processed_data, dict):
                        processed_data = ext_result.processed_data
                        if 'routing_action' in processed_data or 'routing_reason' in processed_data:
                            from src.api.agents.document.models.document_models import RoutingDecision, RoutingAction
                            try:
                                routing_decision = RoutingDecision(
                                    routing_action=RoutingAction(processed_data.get("routing_action", "flag_review")),
                                    routing_reason=processed_data.get("routing_reason", ""),
                                    wms_integration_status=processed_data.get("wms_integration_status", "pending"),
                                    wms_integration_data=processed_data.get("wms_integration_data", {}),
                                    human_review_required=processed_data.get("human_review_required", False),
                                )
                                logger.info(f"Extracted routing_decision from routing stage for document {document_id}")
                                break
                            except Exception as rd_error:
                                logger.warning(f"Failed to create RoutingDecision from routing stage: {rd_error}")
        
        if routing_decision and isinstance(routing_decision, dict):
            from src.api.agents.document.models.document_models import RoutingDecision, RoutingAction
            try:
                routing_decision = RoutingDecision(
                    routing_action=RoutingAction(routing_decision.get("routing_action", "flag_review")),
                    routing_reason=routing_decision.get("routing_reason", ""),
                    wms_integration_status=routing_decision.get("wms_integration_status", "pending"),
                    wms_integration_data=routing_decision.get("wms_integration_data", {}),
                    human_review_required=routing_decision.get("human_review_required", False),
                )
            except Exception as rd_error:
                logger.warning(f"Failed to convert routing_decision to RoutingDecision object: {rd_error}")
                routing_decision = None
        
        # Get extracted_fields and confidence_scores from result if available
        extracted_fields = result.get("extracted_fields", {})
        confidence_scores = result.get("confidence_scores", {})
        
        # Log what we're returning for debugging
        logger.info(f"Returning document results for {_sanitize_log_data(document_id)}:")
        logger.info(f"  - extracted_fields keys: {list(extracted_fields.keys()) if extracted_fields else 'empty'}")
        logger.info(f"  - confidence_scores keys: {list(confidence_scores.keys()) if confidence_scores else 'empty'}")
        logger.info(f"  - extraction_results stages: {[r.stage for r in extraction_results if hasattr(r, 'stage')]}")
        
        return DocumentResultsResponse(
            document_id=document_id,
            filename=filename,
            document_type=document_type,
            extraction_results=extraction_results,
            quality_score=quality_score,
            routing_decision=routing_decision,
            search_metadata=None,
            processing_summary={
                "total_processing_time": result.get("processing_time_ms", 0),
                "stages_completed": result.get("processing_stages", [r.stage for r in extraction_results if hasattr(r, "stage")]),
                "confidence_scores": confidence_scores,
                "is_mock_data": result.get("is_mock", False),  # Indicate if this is mock data
                "extracted_fields": extracted_fields,  # Include flattened extracted fields for frontend
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Results retrieval", e)


@router.post("/search", response_model=DocumentSearchResponse)
async def search_documents(
    request: DocumentSearchRequest,
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Search processed documents by content or metadata.

    Args:
        request: Search request with query and filters
        tools: Document action tools dependency

    Returns:
        DocumentSearchResponse with matching documents
    """
    try:
        logger.info(f"Searching documents with query: {_sanitize_log_data(request.query)}")

        result = await tools.search_documents(
            search_query=request.query, filters=request.filters or {}
        )
        _check_result_success(result, "Document search")

        return DocumentSearchResponse(
            results=result["results"],
            total_count=result["total_count"],
            query=request.query,
            search_time_ms=result["search_time_ms"],
        )

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Document search", e)


@router.post("/validate/{document_id}", response_model=DocumentValidationResponse)
async def validate_document(
    document_id: str,
    request: DocumentValidationRequest,
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Validate document extraction quality and accuracy.

    Args:
        document_id: Document ID to validate
        request: Validation request with type and rules
        tools: Document action tools dependency

    Returns:
        DocumentValidationResponse with validation results
    """
    try:
        logger.info(f"Validating document: {_sanitize_log_data(document_id)}")

        result = await tools.validate_document_quality(
            document_id=document_id, validation_type=request.validation_type
        )
        _check_result_success(result, "Document validation")

        return DocumentValidationResponse(
            document_id=document_id,
            validation_status="completed",
            quality_score=result["quality_score"],
            validation_notes=(
                request.validation_rules.get("notes")
                if request.validation_rules
                else None
            ),
            validated_by=request.reviewer_id or "system",
            validation_timestamp=datetime.now(),
        )

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Document validation", e)


@router.get("/analytics")
async def get_document_analytics(
    time_range: str = "week",
    metrics: Optional[List[str]] = None,
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Get analytics and metrics for document processing.

    Args:
        time_range: Time range for analytics (today, week, month)
        metrics: Specific metrics to retrieve
        tools: Document action tools dependency

    Returns:
        Analytics data with metrics and trends
    """
    try:
        logger.info(f"Getting document analytics for time range: {time_range}")

        result = await tools.get_document_analytics(
            time_range=time_range, metrics=metrics or []
        )
        _check_result_success(result, "Analytics retrieval")

        return {
            "time_range": time_range,
            "metrics": result["metrics"],
            "trends": result["trends"],
            "summary": result["summary"],
            "generated_at": datetime.now(),
        }

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Analytics retrieval", e)


@router.post("/approve/{document_id}")
async def approve_document(
    document_id: str,
    approver_id: str = Form(...),
    approval_notes: Optional[str] = Form(default=None),
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Approve document for WMS integration.

    Args:
        document_id: Document ID to approve
        approver_id: User ID of approver
        approval_notes: Approval notes
        tools: Document action tools dependency

    Returns:
        Approval confirmation
    """
    try:
        logger.info(f"Approving document: {_sanitize_log_data(document_id)}")

        result = await tools.approve_document(
            document_id=document_id,
            approver_id=approver_id,
            approval_notes=approval_notes,
        )
        _check_result_success(result, "Document approval")

        return {
            "document_id": document_id,
            "approval_status": "approved",
            "approver_id": approver_id,
            "approval_timestamp": datetime.now(),
            "approval_notes": approval_notes,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Document approval", e)


@router.post("/reject/{document_id}")
async def reject_document(
    document_id: str,
    rejector_id: str = Form(...),
    rejection_reason: str = Form(...),
    suggestions: Optional[str] = Form(default=None),
    tools: DocumentActionTools = Depends(get_document_tools),
):
    """
    Reject document and provide feedback.

    Args:
        document_id: Document ID to reject
        rejector_id: User ID of rejector
        rejection_reason: Reason for rejection
        suggestions: Suggestions for improvement
        tools: Document action tools dependency

    Returns:
        Rejection confirmation
    """
    try:
        logger.info(f"Rejecting document: {_sanitize_log_data(document_id)}")

        suggestions_list = _parse_json_form_data(suggestions, [])
        if suggestions and not suggestions_list:
            # If parsing failed, treat as single string
            suggestions_list = [suggestions]

        result = await tools.reject_document(
            document_id=document_id,
            rejector_id=rejector_id,
            rejection_reason=rejection_reason,
            suggestions=suggestions_list,
        )
        _check_result_success(result, "Document rejection")

        return {
            "document_id": document_id,
            "rejection_status": "rejected",
            "rejector_id": rejector_id,
            "rejection_reason": rejection_reason,
            "suggestions": suggestions_list,
            "rejection_timestamp": datetime.now(),
        }

    except HTTPException:
        raise
    except Exception as e:
        raise _handle_endpoint_error("Document rejection", e)


async def process_document_background(
    document_id: str,
    file_path: str,
    document_type: str,
    user_id: str,
    metadata: Dict[str, Any],
):
    """Watchdog wrapper: a document must never sit in 'processing' forever.
    Caps the whole pipeline and always resolves to completed or failed."""
    try:
        await asyncio.wait_for(
            _process_document_pipeline(document_id, file_path, document_type, user_id, metadata),
            timeout=200,
        )
    except asyncio.TimeoutError:
        logger.error(f"Document {_sanitize_log_data(document_id)} timed out; marking failed")
        try:
            tools = await get_document_tools()
            if document_id in tools.document_statuses:
                d = tools.document_statuses[document_id]
                d["status"] = ProcessingStage.FAILED
                d["progress"] = 0
                d["current_stage"] = "Failed: processing timed out"
                tools._save_status_data()
        except Exception:
            pass
    except Exception as e:
        logger.error(f"Document {_sanitize_log_data(document_id)} watchdog error: {e}")


NO_TEXT_LAYER = (
    "No text layer: this looks like a scanned or image-only PDF. "
    "This app reads text-based PDFs only; it has no OCR."
)


def _no_text_reason(file_path: str, pages_read: int, read_error: str) -> str:
    """Why no text came out, in words a person can act on."""
    if read_error:
        return f"The file could not be read ({read_error}). Nothing was extracted."
    if not file_path.lower().endswith(".pdf"):
        return "This is an image file. This app reads text-based PDFs only; it has no OCR."
    if not pages_read:
        return "The PDF has no pages. Nothing was extracted."
    return NO_TEXT_LAYER


async def _process_document_pipeline(
    document_id: str,
    file_path: str,
    document_type: str,
    user_id: str,
    metadata: Dict[str, Any],
):
    """Process an uploaded document on the free stack: extract text with
    pdfplumber, then use the LLM (Groq) to pull structured fields. Updates the
    document status through to COMPLETED so the UI shows a real result."""
    tools = await get_document_tools()

    async def _sync_db(status_value: str, stage: str, error: str = None):
        """Mirror progress into the documents table.

        GET /status reads the database first and only falls back to the JSON
        store. This pipeline wrote the JSON store alone, so the row stayed at
        'uploaded' forever: the backend would extract a whole invoice while the
        UI polled and saw "Preprocessing 0%" indefinitely. Two stores, one
        truth — so write both.
        """
        try:
            if getattr(tools, "use_database", False) and getattr(tools, "db_service", None):
                await tools.db_service.update_document_status(
                    document_id=document_id,
                    status=status_value,
                    processing_stage=stage,
                    error_message=error,
                )
        except Exception as sync_error:  # never let bookkeeping fail the run
            logger.warning(f"Could not sync status to database: {sync_error}")

    def _set(stage_name, current, progress, status=ProcessingStage.PREPROCESSING):
        if document_id in tools.document_statuses:
            d = tools.document_statuses[document_id]
            d["status"] = status
            d["current_stage"] = current
            d["progress"] = progress
            for s in d.get("stages", []):
                if s["name"] == stage_name:
                    s["status"] = "processing"
            tools._save_status_data()

    try:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        _set("preprocessing", "Extracting text", 25)
        await _sync_db("preprocessing", "preprocessing")

        # --- 1. Extract text (in a worker thread: pdfplumber is CPU-bound and
        #        would otherwise block the event loop and freeze the whole API) ---
        # Page counts matter to the reader ("15 of 121 pages read"), so return
        # them alongside the text instead of reporting total_pages: 0.
        def _extract_text() -> Dict[str, Any]:
            if file_path.lower().endswith(".pdf"):
                import pdfplumber
                out = []
                with pdfplumber.open(file_path) as pdf:
                    total = len(pdf.pages)
                    read = 0
                    for page in pdf.pages[:MAX_PDF_PAGES]:
                        out.append(page.extract_text() or "")
                        read += 1
                        if sum(len(p) for p in out) > MAX_EXTRACT_CHARS:
                            break
                return {"text": "\n".join(out), "pages_total": total, "pages_read": read}
            if file_path.lower().endswith((".txt", ".md", ".csv")):
                with open(file_path, "r", errors="ignore") as f:
                    body = f.read()
                return {"text": body, "pages_total": 1, "pages_read": 1}
            return {"text": "", "pages_total": 0, "pages_read": 0}

        text = ""
        pages_total = pages_read = 0
        read_error = ""
        try:
            extracted = await asyncio.wait_for(asyncio.to_thread(_extract_text), timeout=90)
            text = extracted["text"]
            pages_total = extracted["pages_total"]
            pages_read = extracted["pages_read"]
        except asyncio.TimeoutError:
            logger.warning(f"Text extraction timed out for {document_id}")
            read_error = "reading it timed out after 90 seconds"
        except Exception as e:
            logger.warning(f"Text extraction issue for {document_id}: {e}")
            read_error = type(e).__name__
        text = (text or "").strip()
        _set("ocr_extraction", "Reading content", 50)
        await _sync_db("ocr_extraction", "ocr_extraction")

        # --- 2. LLM structured extraction (Groq) ---
        structured: Dict[str, Any] = {}
        summary = ""
        if text:
            try:
                from src.api.services.llm.nim_client import get_nim_client
                client = await get_nim_client()
                prompt = (
                    "You are a warehouse document extraction assistant. From the document text "
                    "below, return ONLY a compact JSON object with keys: document_type, vendor, "
                    "document_date, total_amount, line_items (array of {description, quantity, "
                    "amount}), and summary (one sentence). Use null when unknown.\n\n"
                    f"DOCUMENT TEXT:\n{text[:6000]}"
                )
                resp = await asyncio.wait_for(
                    client.generate_response(
                        [{"role": "user", "content": prompt}], temperature=0.1, max_tokens=800
                    ),
                    timeout=60,
                )
                content = resp.content.strip()
                if "```" in content:
                    content = content.split("```")[1].replace("json", "", 1).strip()
                import json as _json
                structured = _json.loads(content)
                summary = structured.get("summary", "")
            except Exception as e:
                logger.warning(f"LLM extraction fell back for {document_id}: {e}")
                summary = text[:200]
                structured = {"document_type": document_type, "summary": summary,
                              "note": "LLM extraction unavailable; showing raw text preview."}
        else:
            structured = {
                "document_type": document_type,
                "note": _no_text_reason(file_path, pages_read, read_error),
            }

        # A document with no text is not a success. It used to be scored 4.2/5
        # and auto-approved, which told the reader the extraction had worked.
        extracted_anything = bool(text) and bool(
            {k: v for k, v in structured.items() if k not in ("note", "document_type", "summary") and v}
        )
        if not text:
            decision, score, routing = "REVIEW_REQUIRED", 1.0, "flag_review"
        elif extracted_anything:
            decision, score, routing = "APPROVE", 4.2, "auto_approve"
        else:
            decision, score, routing = "REVIEW_REQUIRED", 2.5, "flag_review"

        _set("llm_processing", "Structuring fields", 75)
        await _sync_db("llm_processing", "llm_processing")

        # --- 3. Finalize: store results + mark completed ---
        exists, _ = tools._check_document_exists(document_id)
        if exists:
            d = tools.document_statuses[document_id]
            d["processing_results"] = {
                "preprocessing": {
                    "pages": pages_total,
                    "pages_read": pages_read,
                    "chars": len(text),
                },
                "ocr": {"text": text[:20000]},
                "llm_processing": {"structured_data": structured, "entities": structured},
                "validation": {"decision": decision, "overall_score": score},
                "routing": {
                    "routing_action": routing,
                    "human_review_required": routing == "flag_review",
                    "routing_reason": (
                        structured["note"]
                        if not text
                        else ("Fields extracted successfully" if extracted_anything
                              else "Text read, but no fields could be identified")
                    ),
                },
                "stored_at": datetime.now().isoformat(),
            }
            d["status"] = ProcessingStage.COMPLETED
            d["progress"] = 100
            d["current_stage"] = "Completed"
            for s in d.get("stages", []):
                s["status"] = "completed"
                s["completed_at"] = datetime.now().isoformat()
            await asyncio.to_thread(tools._save_status_data)
        await _sync_db("completed", "completed")
        logger.info(f"Document {_sanitize_log_data(document_id)} processed successfully")

    except Exception as e:
        logger.error(
            f"Document processing failed for {_sanitize_log_data(document_id)}: {e}",
            exc_info=True,
        )
        if document_id in tools.document_statuses:
            d = tools.document_statuses[document_id]
            d["status"] = ProcessingStage.FAILED
            d["progress"] = 0
            d["current_stage"] = "Failed"
            # Record *why*. Failed documents previously carried
            # error_message: None, so the UI could only say "Failed" and the
            # person had no idea whether it was the file, the key or the parser.
            d["error_message"] = f"{type(e).__name__}: {e}"[:500]
            for stage in d.get("stages", []):
                if stage.get("status") == "processing":
                    stage["status"] = "failed"
                    stage["error_message"] = str(e)[:300]
            try:
                tools._save_status_data()
            except Exception:
                pass
        await _sync_db("failed", "failed", error=str(e)[:300])



@router.get("/health")
async def document_health_check():
    """Health check endpoint for document processing service."""
    return {
        "status": "healthy",
        "service": "document_processing",
        "timestamp": datetime.now(),
        "version": "1.0.0",
    }
