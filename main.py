"""
FastAPI endpoint for AI-powered quiz content generation.
Supports 9 question types: MCQ, True/False, Fill in the Blank, Code Order,
Matching, Multi Select, Image MCQ, Spot the Bug, and Word Scramble.

Matches the frontend QuestionSchema format for direct integration with the
Create Quiz flow.
"""

import json
import os
import uuid
from typing import List, Optional

import fitz  # PyMuPDF
import google.generativeai as genai
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Load environment variables
load_dotenv()

# Configure Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY environment variable is not set")

genai.configure(api_key=GEMINI_API_KEY)

# ============== Constants ==============

ALLOWED_QUESTION_TYPES = {
    "mcq", "true_false", "fill_blank", "code_order",
    "matching", "multi_select", "image_mcq", "spot_bug", "word_scramble"
}

ALLOWED_DIFFICULTIES = {"easy", "medium", "hard"}

# ============== FastAPI App ==============

app = FastAPI(
    title="AI Quiz Generator - Quria",
    description=(
        "Generate quiz questions using Gemini AI. "
        "Supports 9 question types compatible with the Quria frontend QuestionSchema."
    ),
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============== Pydantic Models ==============

class QuestionOption(BaseModel):
    """A single option for a question."""
    id: str
    text: str
    isCorrect: Optional[bool] = None
    imageUrl: Optional[str] = None
    side: Optional[str] = None  # "left" or "right" for matching


class GeneratedQuestion(BaseModel):
    """A generated question matching the frontend QuestionSchema."""
    type: str
    content: str
    options: List[QuestionOption] = []
    correctAnswer: str
    points: int = 10
    order: int
    explanation: str


class AIGenerateResponseData(BaseModel):
    """The data payload inside a successful response."""
    draftId: str
    topic: str
    difficulty: str
    generatedQuestions: List[dict]
    questionCount: int


class AIGenerateSuccessResponse(BaseModel):
    """Top-level success response."""
    success: bool = True
    data: AIGenerateResponseData
    message: str


class AIGenerateErrorResponse(BaseModel):
    """Top-level error response."""
    success: bool = False
    error: str
    message: str


# ============== Helper Functions ==============

def extract_text_from_pdf(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract text from a PDF file using PyMuPDF."""
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text_parts = []
        num_pages = len(doc)

        for page_num in range(num_pages):
            page = doc.load_page(page_num)
            text_parts.append(page.get_text())

        doc.close()
        return "\n\n".join(text_parts), num_pages
    except Exception as e:
        raise HTTPException(status_code=400, detail=json.dumps({
            "success": False,
            "error": "PDF_PARSE_ERROR",
            "message": f"Failed to extract text from PDF: {str(e)}"
        }))


def build_gemini_prompt(
    topic: str,
    difficulty: str,
    question_count: int,
    question_types: List[str],
    source_text: str,
    additional_instructions: Optional[str] = None,
) -> str:
    """Build the full Gemini prompt with examples for each question type."""

    type_examples = {
        "mcq": """\
**mcq — Multiple Choice** (exactly 4 options, one correct):
{
  "type": "mcq",
  "content": "What is the time complexity of searching in a balanced BST?",
  "options": [
    { "id": "opt_1", "text": "O(log n)", "isCorrect": true },
    { "id": "opt_2", "text": "O(n)", "isCorrect": false },
    { "id": "opt_3", "text": "O(n log n)", "isCorrect": false },
    { "id": "opt_4", "text": "O(1)", "isCorrect": false }
  ],
  "correctAnswer": "opt_1",
  "points": 10,
  "order": 1,
  "explanation": "In a balanced BST, each comparison eliminates half the remaining nodes."
}
Rules: exactly 4 options, IDs opt_1–opt_4, exactly one isCorrect:true, correctAnswer = that option's id.""",

        "true_false": """\
**true_false — True or False** (exactly 2 options):
{
  "type": "true_false",
  "content": "In a BST, the left child is always greater than the parent.",
  "options": [
    { "id": "opt_1", "text": "True", "isCorrect": false },
    { "id": "opt_2", "text": "False", "isCorrect": true }
  ],
  "correctAnswer": "opt_2",
  "points": 10,
  "order": 1,
  "explanation": "In a BST, the left child is always LESS than the parent."
}
Rules: exactly 2 options — opt_1="True", opt_2="False". correctAnswer = opt_1 or opt_2.""",

        "fill_blank": """\
**fill_blank — Fill in the Blank** (no options):
{
  "type": "fill_blank",
  "content": "The process of visiting all nodes from smallest to largest is called ______ traversal.",
  "options": [],
  "correctAnswer": "inorder",
  "points": 10,
  "order": 1,
  "explanation": "Inorder traversal visits left, root, then right subtree."
}
Rules: options is EMPTY array []. correctAnswer is plain text. Use ______ (6 underscores) for blank. Answer should be a single word or short phrase.""",

        "code_order": """\
**code_order — Code Ordering** (arrange lines):
{
  "type": "code_order",
  "content": "Arrange the following lines to implement an iterative BST search:",
  "options": [
    { "id": "opt_1", "text": "def search(root, key):" },
    { "id": "opt_2", "text": "    current = root" },
    { "id": "opt_3", "text": "    while current is not None:" },
    { "id": "opt_4", "text": "        if key == current.val:" },
    { "id": "opt_5", "text": "            return True" },
    { "id": "opt_6", "text": "    return False" }
  ],
  "correctAnswer": "[\\"opt_1\\",\\"opt_2\\",\\"opt_3\\",\\"opt_4\\",\\"opt_5\\",\\"opt_6\\"]",
  "points": 10,
  "order": 1,
  "explanation": "The function sets current to root, then iterates comparing the key."
}
Rules: options are code lines (no isCorrect field). correctAnswer is a JSON-STRING of an ordered array of option IDs. 4–10 options recommended.""",

        "matching": """\
**matching — Matching Pairs**:
{
  "type": "matching",
  "content": "Match each BST operation with its average-case time complexity:",
  "options": [
    { "id": "left_1", "text": "Search", "side": "left" },
    { "id": "left_2", "text": "Insert", "side": "left" },
    { "id": "left_3", "text": "Find Min", "side": "left" },
    { "id": "right_1", "text": "O(log n)", "side": "right" },
    { "id": "right_2", "text": "O(log n)", "side": "right" },
    { "id": "right_3", "text": "O(log n)", "side": "right" }
  ],
  "correctAnswer": "{\\"left_1\\":\\"right_1\\",\\"left_2\\":\\"right_2\\",\\"left_3\\":\\"right_3\\"}",
  "points": 10,
  "order": 1,
  "explanation": "All three operations follow a root-to-leaf path, giving O(log n)."
}
Rules: options split by "side" field ("left"/"right"). IDs: left_1..left_N, right_1..right_N. correctAnswer is a JSON-STRING of an object mapping left IDs to right IDs. 3–5 pairs.""",

        "multi_select": """\
**multi_select — Multiple Correct Answers**:
{
  "type": "multi_select",
  "content": "Which of the following are valid BST properties? (Select all that apply)",
  "options": [
    { "id": "opt_1", "text": "Left subtree values < root", "isCorrect": true },
    { "id": "opt_2", "text": "Right subtree values > root", "isCorrect": true },
    { "id": "opt_3", "text": "Must be a complete binary tree", "isCorrect": false },
    { "id": "opt_4", "text": "Inorder traversal gives sorted order", "isCorrect": true },
    { "id": "opt_5", "text": "Every node must have two children", "isCorrect": false }
  ],
  "correctAnswer": "[\\"opt_1\\",\\"opt_2\\",\\"opt_4\\"]",
  "points": 10,
  "order": 1,
  "explanation": "BSTs require left < root < right and inorder produces sorted output."
}
Rules: 4–6 options, multiple isCorrect:true. correctAnswer is a JSON-STRING of an array of correct option IDs. At least 2 correct.""",

        "image_mcq": """\
**image_mcq — Image-Based MCQ**:
{
  "type": "image_mcq",
  "content": "Which of the following diagrams represents a valid BST?",
  "options": [
    { "id": "opt_1", "text": "Tree A", "isCorrect": true, "imageUrl": "" },
    { "id": "opt_2", "text": "Tree B", "isCorrect": false, "imageUrl": "" },
    { "id": "opt_3", "text": "Tree C", "isCorrect": false, "imageUrl": "" },
    { "id": "opt_4", "text": "Tree D", "isCorrect": false, "imageUrl": "" }
  ],
  "correctAnswer": "opt_1",
  "points": 10,
  "order": 1,
  "explanation": "Tree A maintains the BST property at every node."
}
Rules: same as mcq but options include "imageUrl" (set to "" since AI cannot make images). Exactly 4 options, one isCorrect:true.""",

        "spot_bug": """\
**spot_bug — Spot the Bug**:
{
  "type": "spot_bug",
  "content": "Which line contains the bug in this BST insert function?",
  "options": [
    { "id": "opt_1", "text": "def insert(root, key):", "isCorrect": false },
    { "id": "opt_2", "text": "    if root is None:", "isCorrect": false },
    { "id": "opt_3", "text": "        return Node(key)", "isCorrect": false },
    { "id": "opt_4", "text": "    if key < root.val:", "isCorrect": false },
    { "id": "opt_5", "text": "        root.right = insert(root.left, key)", "isCorrect": true },
    { "id": "opt_6", "text": "    else:", "isCorrect": false },
    { "id": "opt_7", "text": "        root.right = insert(root.right, key)", "isCorrect": false },
    { "id": "opt_8", "text": "    return root", "isCorrect": false }
  ],
  "correctAnswer": "opt_5",
  "points": 10,
  "order": 1,
  "explanation": "Line 5 incorrectly assigns to root.right instead of root.left."
}
Rules: options are code lines, exactly one isCorrect:true (the buggy line). correctAnswer = that option's id. 4–8 lines recommended.""",

        "word_scramble": """\
**word_scramble — Word Scramble** (no options):
{
  "type": "word_scramble",
  "content": "Unscramble the letters to form a BST traversal type:",
  "options": [],
  "correctAnswer": "preorder",
  "points": 10,
  "order": 1,
  "explanation": "Preorder traversal visits root, left subtree, then right subtree."
}
Rules: options is EMPTY array []. correctAnswer is a single word (no spaces). The frontend scrambles the letters.""",
    }

    # Build only the requested types
    selected_examples = "\n\n".join(
        type_examples[t] for t in question_types if t in type_examples
    )

    types_str = ", ".join(question_types)

    extra = ""
    if additional_instructions:
        extra = f"\n\nADDITIONAL INSTRUCTIONS FROM THE TEACHER:\n{additional_instructions}"

    prompt = f"""You are an expert educational content creator for a quiz platform.

TOPIC: {topic}
DIFFICULTY: {difficulty}
TASK: Generate exactly {question_count} quiz questions using these types: {types_str}

DIFFICULTY LEVEL GUIDE:
- easy: Basic recall, straightforward questions, simple vocabulary
- medium: Application-level, requires understanding of concepts
- hard: Analysis/synthesis-level, tricky distractors, edge cases

ALL questions MUST use difficulty "{difficulty}".

QUESTION TYPE FORMATS (use ONLY these formats exactly):

{selected_examples}

CRITICAL REQUIREMENTS:
1. Generate EXACTLY {question_count} questions total.
2. Use ONLY these question types: {types_str}
3. Distribute question types as evenly as possible among the requested types.
4. Set the "order" field to 1, 2, 3, ... for each question in sequence.
5. All "points" should be 10.
6. Cover concepts from different areas of the source material.
7. Each question must test a distinct, important concept.
8. All questions must be clear, educational, and unambiguous.
9. IMPORTANT: For code_order, matching, and multi_select the "correctAnswer" must be a STRINGIFIED JSON (use escaped quotes), NOT a raw JSON object/array.
10. IMPORTANT: Every question MUST have all the fields shown in the example: type, content, options, correctAnswer, points, order, explanation.

OUTPUT FORMAT: Return ONLY a valid JSON array. No markdown, no triple-backticks, no explanation text — ONLY the raw JSON array.
{extra}

SOURCE MATERIAL:
{source_text}
"""
    return prompt


def validate_generated_questions(questions: list, allowed_types: List[str]) -> list:
    """Validate and clean up the generated questions."""
    if not isinstance(questions, list):
        raise ValueError("Response is not a JSON array")

    for i, q in enumerate(questions):
        idx = i + 1
        if "type" not in q:
            raise ValueError(f"Question {idx} missing 'type' field")

        q_type = q["type"]
        if q_type not in ALLOWED_QUESTION_TYPES:
            raise ValueError(
                f"Question {idx} has invalid type: '{q_type}'. "
                f"Allowed: {', '.join(sorted(ALLOWED_QUESTION_TYPES))}"
            )

        # Ensure core fields exist
        for field in ("content", "correctAnswer", "points", "order", "explanation"):
            if field not in q:
                raise ValueError(f"Question {idx} (type={q_type}) missing '{field}'")

        # Ensure options is a list
        if "options" not in q:
            q["options"] = []
        if not isinstance(q["options"], list):
            raise ValueError(f"Question {idx}: options must be an array")

        # Type-specific validation
        if q_type == "mcq":
            if len(q["options"]) != 4:
                raise ValueError(f"MCQ question {idx}: must have exactly 4 options")
            correct_count = sum(1 for o in q["options"] if o.get("isCorrect"))
            if correct_count != 1:
                raise ValueError(f"MCQ question {idx}: must have exactly 1 correct option")

        elif q_type == "true_false":
            if len(q["options"]) != 2:
                raise ValueError(f"True/False question {idx}: must have exactly 2 options")

        elif q_type == "fill_blank":
            if q["options"]:
                q["options"] = []  # Force empty

        elif q_type == "code_order":
            if len(q["options"]) < 4:
                raise ValueError(f"Code Order question {idx}: must have at least 4 options")
            # Validate correctAnswer is parseable JSON string
            try:
                parsed = json.loads(q["correctAnswer"])
                if not isinstance(parsed, list):
                    raise ValueError("not a list")
            except (json.JSONDecodeError, ValueError):
                raise ValueError(
                    f"Code Order question {idx}: correctAnswer must be a JSON string array"
                )

        elif q_type == "matching":
            left_count = sum(1 for o in q["options"] if o.get("side") == "left")
            right_count = sum(1 for o in q["options"] if o.get("side") == "right")
            if left_count < 2 or right_count < 2:
                raise ValueError(
                    f"Matching question {idx}: need at least 2 left and 2 right options"
                )
            try:
                parsed = json.loads(q["correctAnswer"])
                if not isinstance(parsed, dict):
                    raise ValueError("not an object")
            except (json.JSONDecodeError, ValueError):
                raise ValueError(
                    f"Matching question {idx}: correctAnswer must be a JSON string object"
                )

        elif q_type == "multi_select":
            if len(q["options"]) < 4:
                raise ValueError(f"Multi-select question {idx}: must have at least 4 options")
            correct_count = sum(1 for o in q["options"] if o.get("isCorrect"))
            if correct_count < 2:
                raise ValueError(f"Multi-select question {idx}: must have at least 2 correct options")
            try:
                parsed = json.loads(q["correctAnswer"])
                if not isinstance(parsed, list):
                    raise ValueError("not a list")
            except (json.JSONDecodeError, ValueError):
                raise ValueError(
                    f"Multi-select question {idx}: correctAnswer must be a JSON string array"
                )

        elif q_type == "image_mcq":
            if len(q["options"]) != 4:
                raise ValueError(f"Image MCQ question {idx}: must have exactly 4 options")
            correct_count = sum(1 for o in q["options"] if o.get("isCorrect"))
            if correct_count != 1:
                raise ValueError(f"Image MCQ question {idx}: must have exactly 1 correct option")
            # Ensure imageUrl exists on each option
            for opt in q["options"]:
                if "imageUrl" not in opt:
                    opt["imageUrl"] = ""

        elif q_type == "spot_bug":
            if len(q["options"]) < 4:
                raise ValueError(f"Spot Bug question {idx}: must have at least 4 options")
            correct_count = sum(1 for o in q["options"] if o.get("isCorrect"))
            if correct_count != 1:
                raise ValueError(f"Spot Bug question {idx}: must have exactly 1 correct (buggy) option")

        elif q_type == "word_scramble":
            if q["options"]:
                q["options"] = []  # Force empty
            if " " in q.get("correctAnswer", ""):
                raise ValueError(f"Word Scramble question {idx}: correctAnswer must be a single word")

    return questions


def generate_questions_with_gemini(
    topic: str,
    difficulty: str,
    question_count: int,
    question_types: List[str],
    source_text: str,
    additional_instructions: Optional[str] = None,
) -> List[dict]:
    """Send the prompt to Gemini and return validated questions."""

    prompt = build_gemini_prompt(
        topic=topic,
        difficulty=difficulty,
        question_count=question_count,
        question_types=question_types,
        source_text=source_text,
        additional_instructions=additional_instructions,
    )

    try:
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content(prompt)
        response_text = response.text.strip()

        # Strip markdown fences if present
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.startswith("```"):
            response_text = response_text[3:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
        response_text = response_text.strip()

        questions = json.loads(response_text)
        questions = validate_generated_questions(questions, question_types)
        return questions

    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=json.dumps({
            "success": False,
            "error": "AI_GENERATION_FAILED",
            "message": f"Failed to parse Gemini response as JSON: {str(e)}"
        }))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=json.dumps({
            "success": False,
            "error": "AI_GENERATION_FAILED",
            "message": f"Error generating questions with Gemini: {str(e)}"
        }))


# ============== Endpoints ==============

@app.post("/api/ai/generate-quiz-content")
async def generate_quiz_content(
    topic: str = Form(..., description="The subject/topic for question generation"),
    difficulty: str = Form(..., description="One of: easy, medium, hard"),
    questionCount: int = Form(default=5, ge=1, le=50, description="Number of questions to generate (1–50)"),
    questionTypes: str = Form(..., description='JSON array of desired types, e.g. ["mcq", "true_false"]'),
    textNotes: Optional[str] = Form(default=None, description="Free-text notes/content as source material"),
    materialId: Optional[str] = Form(default=None, description="ID of an existing uploaded Material (not supported in standalone mode)"),
    pdfFile: Optional[UploadFile] = File(default=None, description="Direct PDF file upload"),
    additionalInstructions: Optional[str] = Form(default=None, description="Extra guidance for the AI"),
):
    """
    Generate AI quiz content matching the frontend QuestionSchema.

    Accepts a topic, difficulty, question count, desired question types, and
    optional source material (PDF file or text notes). Returns questions ready
    for the Create Quiz flow.
    """

    # --- Validate difficulty ---
    if difficulty not in ALLOWED_DIFFICULTIES:
        return JSONResponse(status_code=400, content={
            "success": False,
            "error": "VALIDATION_ERROR",
            "message": f"Invalid difficulty: '{difficulty}'. Allowed: easy, medium, hard"
        })

    # --- Parse and validate questionTypes ---
    try:
        parsed_types = json.loads(questionTypes)
        if not isinstance(parsed_types, list) or len(parsed_types) == 0:
            raise ValueError("Must be a non-empty array")
    except (json.JSONDecodeError, ValueError) as e:
        return JSONResponse(status_code=400, content={
            "success": False,
            "error": "VALIDATION_ERROR",
            "message": f"questionTypes must be a valid JSON array of strings. Error: {str(e)}"
        })

    invalid_types = [t for t in parsed_types if t not in ALLOWED_QUESTION_TYPES]
    if invalid_types:
        return JSONResponse(status_code=400, content={
            "success": False,
            "error": "INVALID_QUESTION_TYPE",
            "message": (
                f"Invalid question type(s): {', '.join(repr(t) for t in invalid_types)}. "
                f"Allowed: {', '.join(sorted(ALLOWED_QUESTION_TYPES))}"
            )
        })

    # --- Handle materialId (not supported in standalone mode) ---
    if materialId:
        return JSONResponse(status_code=404, content={
            "success": False,
            "error": "MATERIAL_NOT_FOUND",
            "message": "materialId is not supported in standalone mode. Use pdfFile or textNotes instead."
        })

    # --- Build source text ---
    source_parts = []
    source_parts.append(f"Topic: {topic}")

    if textNotes:
        source_parts.append(f"\nText Notes:\n{textNotes}")

    if pdfFile:
        # Validate PDF
        if pdfFile.filename and not pdfFile.filename.lower().endswith(".pdf"):
            return JSONResponse(status_code=400, content={
                "success": False,
                "error": "PDF_PARSE_ERROR",
                "message": "Only PDF files are accepted."
            })

        try:
            pdf_bytes = await pdfFile.read()
        except Exception as e:
            return JSONResponse(status_code=400, content={
                "success": False,
                "error": "PDF_PARSE_ERROR",
                "message": f"Failed to read uploaded file: {str(e)}"
            })

        if len(pdf_bytes) == 0:
            return JSONResponse(status_code=400, content={
                "success": False,
                "error": "PDF_PARSE_ERROR",
                "message": "Uploaded PDF file is empty."
            })

        extracted_text, num_pages = extract_text_from_pdf(pdf_bytes)

        if not extracted_text.strip():
            return JSONResponse(status_code=400, content={
                "success": False,
                "error": "PDF_PARSE_ERROR",
                "message": "No text could be extracted from the PDF. The file may be image-based or corrupted."
            })

        source_parts.append(
            f"\nExtracted PDF Content ({num_pages} pages):\n{extracted_text}"
        )

    # Ensure at least some source content
    if len(source_parts) == 1 and not textNotes and not pdfFile:
        # Only topic was provided — that's fine per spec, but warn
        source_parts.append(
            "\n(No additional source material provided. Generate questions based on the topic using your knowledge.)"
        )

    source_text = "\n".join(source_parts)

    # Limit source text to avoid token overflow
    max_chars = 100_000
    if len(source_text) > max_chars:
        source_text = source_text[:max_chars]

    # --- Console logging ---
    print(f"\n{'='*60}")
    print("AI Quiz Content Generation Request:")
    print(f"  Topic:          {topic}")
    print(f"  Difficulty:     {difficulty}")
    print(f"  Question Count: {questionCount}")
    print(f"  Question Types: {parsed_types}")
    print(f"  Has Text Notes: {bool(textNotes)}")
    print(f"  Has PDF:        {pdfFile is not None}")
    print(f"  Extra Instruct: {additionalInstructions or '(none)'}")
    print(f"  Source length:  {len(source_text)} chars")
    print(f"{'='*60}\n")

    # --- Generate questions ---
    try:
        questions = generate_questions_with_gemini(
            topic=topic,
            difficulty=difficulty,
            question_count=questionCount,
            question_types=parsed_types,
            source_text=source_text,
            additional_instructions=additionalInstructions,
        )
    except HTTPException as e:
        # Re-parse the detail JSON we packed earlier
        try:
            err = json.loads(e.detail)
        except Exception:
            err = {
                "success": False,
                "error": "AI_GENERATION_FAILED",
                "message": str(e.detail),
            }
        return JSONResponse(status_code=e.status_code, content=err)

    # --- Console output ---
    print(f"\n{'='*60}")
    print("GENERATED QUIZ QUESTIONS:")
    print(f"{'='*60}")
    print(json.dumps(questions, indent=2))
    print(f"{'='*60}")
    print(f"Total generated: {len(questions)}")
    print(f"{'='*60}\n")

    # --- Build response ---
    draft_id = str(uuid.uuid4())

    return {
        "success": True,
        "data": {
            "draftId": draft_id,
            "topic": topic,
            "difficulty": difficulty,
            "generatedQuestions": questions,
            "questionCount": len(questions),
        },
        "message": "Questions generated successfully. Please review before publishing.",
    }


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "message": "AI Quiz Generator API - Quria",
        "version": "3.0.0",
        "docs": "/docs",
        "endpoint": "POST /api/ai/generate-quiz-content",
        "parameters": {
            "topic": "Subject/topic for question generation (required)",
            "difficulty": "easy | medium | hard (required)",
            "questionCount": "Number of questions, 1–50 (default: 5)",
            "questionTypes": 'JSON array of types, e.g. ["mcq", "true_false"] (required)',
            "textNotes": "Free-text notes as source material (optional)",
            "pdfFile": "PDF file upload (optional)",
            "additionalInstructions": "Extra guidance for the AI (optional)",
        },
        "supported_question_types": sorted(ALLOWED_QUESTION_TYPES),
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
