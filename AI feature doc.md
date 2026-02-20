# AI Content Generation Endpoint — Specification

## Overview

A single endpoint that accepts a topic, difficulty, question count, desired question types, and optional source material (PDF file or text notes), then returns AI-generated quiz questions in the exact format consumed by the existing **Create Quiz** flow.

---

## Endpoint

```
POST /api/ai/generate-quiz-content
```

**Auth**: Faculty-only (requires valid JWT)

---

## Request

### Content-Type: `multipart/form-data`

Using multipart to support optional PDF upload alongside JSON parameters.

| Field | Type | Required | Description |
|---|---|---|---|
| `topic` | `string` | **Yes** | The subject/topic for question generation (e.g., `"Binary Search Trees"`) |
| `difficulty` | `string` | **Yes** | One of: `easy`, `medium`, `hard` |
| `questionCount` | `integer` | **Yes** | Number of questions to generate (1–50) |
| `questionTypes` | `string` (JSON array) | **Yes** | JSON array of desired types, e.g., `["mcq", "fill_blank", "code_order"]` |
| `textNotes` | `string` | No | Free-text notes/content to use as source material |
| `materialId` | `string` (UUID) | No | ID of an existing uploaded `Material` (PDF) to extract content from |
| `pdfFile` | `File` (binary) | No | Direct PDF file upload (alternative to `materialId`) |
| `additionalInstructions` | `string` | No | Extra guidance for the AI (e.g., `"Focus on time complexity"`, `"Use Python examples"`) |

> At least one source must be provided: `topic` alone is valid, but combining it with `textNotes`, `materialId`, or `pdfFile` produces better results.

### Allowed `questionTypes` Values

These match the `QuestionType` enum used throughout the application:

| Value | Display Name | Description |
|---|---|---|
| `mcq` | Multiple Choice | Single correct answer from 4 options |
| `true_false` | True / False | Two options — True or False |
| `fill_blank` | Fill in the Blank | Student types a text answer |
| `code_order` | Code Order | Arrange code lines in correct sequence |
| `matching` | Matching | Match left-column items to right-column items |
| `multi_select` | Multi Select | Multiple correct answers from options |
| `image_mcq` | Image MCQ | MCQ but options can include image URLs |
| `spot_bug` | Spot the Bug | Identify the buggy line from code options |
| `word_scramble` | Word Scramble | Unscramble letters to form the correct word |

### Allowed `difficulty` Values

| Value | Expected Behavior |
|---|---|
| `easy` | Basic recall, straightforward questions, simple vocabulary |
| `medium` | Application-level, requires understanding of concepts |
| `hard` | Analysis/synthesis-level, tricky distractors, edge cases |

### Example Request

```bash
curl -X POST http://localhost:8000/api/ai/generate-quiz-content \
  -H "Authorization: Bearer <token>" \
  -F 'topic=Binary Search Trees' \
  -F 'difficulty=medium' \
  -F 'questionCount=5' \
  -F 'questionTypes=["mcq", "code_order", "fill_blank", "true_false", "matching"]' \
  -F 'textNotes=A BST is a binary tree where each node has at most two children...' \
  -F 'additionalInstructions=Use Python-style pseudocode for code questions'
```

---

## Response

### Success Response

```json
{
  "success": true,
  "data": {
    "draftId": "a1b2c3d4-...",
    "topic": "Binary Search Trees",
    "difficulty": "medium",
    "generatedQuestions": [ ... ],
    "questionCount": 5
  },
  "message": "Questions generated successfully. Please review before publishing."
}
```

### `generatedQuestions` Array

Each element is a question object in the **exact format** accepted by the `QuizCreate` → `QuestionSchema`:

```typescript
{
  type: QuestionType;       // "mcq" | "true_false" | "fill_blank" | ... 
  content: string;          // The question text
  options: QuestionOption[]; // Array of options (structure varies by type)
  correctAnswer: string;    // Correct answer (format varies by type, see below)
  points: number;           // Default 10
  order: number;            // 1-based index
  explanation: string;      // Explanation shown after quiz
}
```

This format is directly compatible with the existing quiz creation flow — the frontend can feed these questions straight into the `POST /api/quizzes` request body's `questions` array, or into the quiz editor state.

---

## Question Format Specification Per Type

### 1. `mcq` — Multiple Choice

```json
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
```

**Rules:**
- Exactly 4 options
- `correctAnswer` = the `id` of the correct option
- Exactly one option has `"isCorrect": true`
- Option IDs follow pattern `opt_1`, `opt_2`, `opt_3`, `opt_4`

---

### 2. `true_false` — True or False

```json
{
  "type": "true_false",
  "content": "In a BST, the left child is always greater than the parent.",
  "options": [
    { "id": "opt_1", "text": "True", "isCorrect": false },
    { "id": "opt_2", "text": "False", "isCorrect": true }
  ],
  "correctAnswer": "opt_2",
  "points": 10,
  "order": 2,
  "explanation": "In a BST, the left child is always LESS than the parent, not greater."
}
```

**Rules:**
- Exactly 2 options: `"True"` and `"False"`
- `correctAnswer` = `"opt_1"` (True) or `"opt_2"` (False)
- Options always use IDs `opt_1` (True), `opt_2` (False)

---

### 3. `fill_blank` — Fill in the Blank

```json
{
  "type": "fill_blank",
  "content": "The process of visiting all nodes in a BST from smallest to largest is called ______ traversal.",
  "options": [],
  "correctAnswer": "inorder",
  "points": 10,
  "order": 3,
  "explanation": "Inorder traversal visits left subtree, root, then right subtree, yielding sorted order."
}
```

**Rules:**
- `options` is an **empty array** `[]`
- `correctAnswer` is the **plain text answer** (case-insensitive comparison at grading)
- Use `______` (6 underscores) in the `content` to indicate the blank
- Answer should be a single word or short phrase

---

### 4. `code_order` — Code Ordering

```json
{
  "type": "code_order",
  "content": "Arrange the following lines to implement an iterative BST search:",
  "options": [
    { "id": "opt_1", "text": "def search(root, key):" },
    { "id": "opt_2", "text": "    current = root" },
    { "id": "opt_3", "text": "    while current is not None:" },
    { "id": "opt_4", "text": "        if key == current.val:" },
    { "id": "opt_5", "text": "            return True" },
    { "id": "opt_6", "text": "        elif key < current.val:" },
    { "id": "opt_7", "text": "            current = current.left" },
    { "id": "opt_8", "text": "        else:" },
    { "id": "opt_9", "text": "            current = current.right" },
    { "id": "opt_10", "text": "    return False" }
  ],
  "correctAnswer": "[\"opt_1\",\"opt_2\",\"opt_3\",\"opt_4\",\"opt_5\",\"opt_6\",\"opt_7\",\"opt_8\",\"opt_9\",\"opt_10\"]",
  "points": 10,
  "order": 4,
  "explanation": "The function starts by setting current to root, then iterates comparing the key."
}
```

**Rules:**
- `options` contains code lines as individual items (typically 4–10 lines)
- No `isCorrect` field needed on options
- `correctAnswer` is a **JSON string** containing an ordered array of option IDs representing the correct sequence
- The options should be presented to the student in a shuffled order (the frontend handles shuffling)
- 4–10 options recommended

---

### 5. `matching` — Matching Pairs

```json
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
  "correctAnswer": "{\"left_1\":\"right_1\",\"left_2\":\"right_2\",\"left_3\":\"right_3\"}",
  "points": 10,
  "order": 5,
  "explanation": "All three operations follow a root-to-leaf path, giving O(log n) in a balanced BST."
}
```

**Rules:**
- Options are split into two groups via the `side` field: `"left"` and `"right"`
- Option IDs: `left_1`, `left_2`, ... for left side; `right_1`, `right_2`, ... for right side
- `correctAnswer` is a **JSON string** containing an object mapping each left ID to its matching right ID
- Equal number of left and right items (typically 3–5 pairs)
- Right-side items may have duplicate text (as in the example), but each has a unique ID

---

### 6. `multi_select` — Multiple Correct Answers

```json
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
  "correctAnswer": "[\"opt_1\",\"opt_2\",\"opt_4\"]",
  "points": 10,
  "order": 6,
  "explanation": "BSTs require left < root < right and inorder traversal produces sorted output. They need not be complete."
}
```

**Rules:**
- 4–6 options, **multiple** have `"isCorrect": true`
- `correctAnswer` is a **JSON string** containing an array of the correct option IDs
- Grading uses partial scoring: `score = max(0, correct_picks - wrong_picks) / total_correct`
- At least 2 correct answers recommended

---

### 7. `image_mcq` — Image-Based MCQ

```json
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
  "order": 7,
  "explanation": "Tree A maintains the BST property at every node."
}
```

**Rules:**
- Same structure as `mcq` but options include an `imageUrl` field
- `imageUrl` can be set to `""` (empty string) when AI-generated — the faculty should upload/attach images during review
- `correctAnswer` = the `id` of the correct option
- Exactly one option has `"isCorrect": true`

> **Note**: AI cannot generate images. The AI should generate the question text and descriptive option text. Faculty must manually attach image URLs during review before publishing.

---

### 8. `spot_bug` — Spot the Bug

```json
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
  "order": 8,
  "explanation": "Line 5 incorrectly assigns to root.right instead of root.left when key < root.val."
}
```

**Rules:**
- Same grading as MCQ (single correct option ID)
- Options represent lines of code, one of which contains a bug
- Exactly one option has `"isCorrect": true` (the buggy line)
- `correctAnswer` = the `id` of the buggy line
- Question `content` should present context about what the code is supposed to do
- 4–8 code lines recommended

---

### 9. `word_scramble` — Word Scramble

```json
{
  "type": "word_scramble",
  "content": "Unscramble the letters to form a BST traversal type:",
  "options": [],
  "correctAnswer": "preorder",
  "points": 10,
  "order": 9,
  "explanation": "Preorder traversal visits root, then left subtree, then right subtree."
}
```

**Rules:**
- `options` is an **empty array** `[]`
- `correctAnswer` is the **plain text word** (case-insensitive comparison at grading)
- The frontend automatically scrambles the letters of `correctAnswer` before presenting them to the student
- Answer should be a **single word** (no spaces)

---

## Integration with Create Quiz Flow

The response from this endpoint produces questions that can be used in two ways:

### Option A: Direct Quiz Creation

The frontend takes `generatedQuestions` from the response and includes them in a `POST /api/quizzes` request:

```json
{
  "title": "BST Quiz",
  "description": "Auto-generated quiz on Binary Search Trees",
  "classId": "uuid-of-class",
  "totalTime": 600,
  "powerups": [],
  "questions": [
    // ... paste generatedQuestions array here, each item already has the right shape
  ]
}
```

No transformation needed — the question objects are directly compatible with `QuestionSchema`.

### Option B: Load into Quiz Editor

The frontend navigates to the quiz creation page with the draft ID:

```
/quiz/create?draft={draftId}
```

The editor pre-fills with the generated questions, allowing the faculty to:
- Edit question text, options, or correct answers
- Remove unwanted questions
- Add additional manual questions
- Attach images for `image_mcq` type
- Adjust points and ordering
- Set quiz metadata (title, time limit, powerups)

---

## Backend Pydantic Schema

```python
class AIGenerateQuizContentRequest(BaseModel):
    """Schema for the new AI content generation endpoint."""
    topic: str
    difficulty: str  # "easy" | "medium" | "hard"
    questionCount: int = Field(ge=1, le=50, default=5)
    questionTypes: List[str]  # ["mcq", "true_false", "fill_blank", ...]
    textNotes: Optional[str] = None
    materialId: Optional[UUID] = None
    additionalInstructions: Optional[str] = None
```

---

## Error Responses

| Status | Code | Scenario |
|---|---|---|
| `400` | `INVALID_QUESTION_TYPE` | One or more values in `questionTypes` are not recognized |
| `400` | `NO_SOURCE_CONTENT` | No `topic`, `textNotes`, `materialId`, or `pdfFile` provided |
| `400` | `PDF_PARSE_ERROR` | Failed to extract text from uploaded PDF |
| `404` | `MATERIAL_NOT_FOUND` | `materialId` references a non-existent material |
| `422` | Validation Error | Missing required fields or invalid types |
| `500` | `AI_GENERATION_FAILED` | AI provider (Gemini) returned an error or unparseable response |

Error response body:

```json
{
  "success": false,
  "error": "INVALID_QUESTION_TYPE",
  "message": "Invalid question type(s): 'essay'. Allowed: mcq, true_false, fill_blank, code_order, matching, multi_select, image_mcq, spot_bug, word_scramble"
}
```

---

## Option ID Convention Summary

| Type | ID Pattern | Example |
|---|---|---|
| `mcq` | `opt_1`, `opt_2`, `opt_3`, `opt_4` | `"correctAnswer": "opt_2"` |
| `true_false` | `opt_1` (True), `opt_2` (False) | `"correctAnswer": "opt_1"` |
| `fill_blank` | — (no options) | `"correctAnswer": "photosynthesis"` |
| `code_order` | `opt_1` through `opt_N` | `"correctAnswer": "[\"opt_1\",\"opt_3\",\"opt_2\"]"` |
| `matching` | `left_1`…`left_N`, `right_1`…`right_N` | `"correctAnswer": "{\"left_1\":\"right_2\",...}"` |
| `multi_select` | `opt_1` through `opt_N` | `"correctAnswer": "[\"opt_1\",\"opt_3\"]"` |
| `image_mcq` | `opt_1`, `opt_2`, `opt_3`, `opt_4` | `"correctAnswer": "opt_3"` |
| `spot_bug` | `opt_1` through `opt_N` | `"correctAnswer": "opt_5"` |
| `word_scramble` | — (no options) | `"correctAnswer": "algorithm"` |

---

## `correctAnswer` Format Summary

| Format | Used By | Example |
|---|---|---|
| **Option ID** (string) | `mcq`, `true_false`, `image_mcq`, `spot_bug` | `"opt_1"` |
| **Plain text** (string) | `fill_blank`, `word_scramble` | `"inorder"` |
| **JSON array string** | `code_order`, `multi_select` | `"[\"opt_1\",\"opt_3\"]"` |
| **JSON object string** | `matching` | `"{\"left_1\":\"right_2\"}"` |

> **Important**: For `code_order`, `matching`, and `multi_select`, the `correctAnswer` value is a **stringified JSON**, not a raw JSON object/array. It must be parseable via `JSON.parse()` / `json.loads()`.
