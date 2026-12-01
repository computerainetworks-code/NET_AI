class QuizQuestion {
  final int id;
  final String questionType;
  final String questionText;
  final String? packetCaptureSnippet;
  final List<String> options;
  final String correctAnswer;
  final String explanation;
  final String sourceReference;

  const QuizQuestion({
    required this.id,
    required this.questionType,
    required this.questionText,
    this.packetCaptureSnippet,
    required this.options,
    required this.correctAnswer,
    required this.explanation,
    required this.sourceReference,
  });

  factory QuizQuestion.fromJson(Map<String, dynamic> json) {
    return QuizQuestion(
      id: (json['id'] as num?)?.toInt() ?? 0,
      questionType: json['question_type']?.toString() ?? 'multiple_choice',
      questionText: json['question_text']?.toString() ?? '',
      packetCaptureSnippet: json['packet_capture_snippet']?.toString(),
      options: (json['options'] as List<dynamic>? ?? [])
          .map((e) => e.toString())
          .toList(),
      correctAnswer: json['correct_answer']?.toString() ?? '',
      explanation: json['explanation']?.toString() ?? '',
      sourceReference:
          json['source_reference']?.toString() ?? 'NES 312 Course Material',
    );
  }
}

class QuizData {
  final String? attemptId;
  final String topic;
  final String difficulty;
  final String language;
  final List<QuizQuestion> questions;

  const QuizData({
    this.attemptId,
    required this.topic,
    required this.difficulty,
    required this.language,
    required this.questions,
  });

  factory QuizData.fromJson(Map<String, dynamic> json) {
    return QuizData(
      attemptId: json['attempt_id']?.toString(),
      topic: json['topic']?.toString() ?? '',
      difficulty: json['difficulty']?.toString() ?? 'medium',
      language: json['language']?.toString() ?? 'en',
      questions: (json['questions'] as List<dynamic>? ?? [])
          .map((e) => QuizQuestion.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}

class QuizAttemptSummary {
  final String id;
  final String topic;
  final String difficulty;
  final int totalQuestions;
  final int? score;
  final String createdAt;

  const QuizAttemptSummary({
    required this.id,
    required this.topic,
    required this.difficulty,
    required this.totalQuestions,
    this.score,
    required this.createdAt,
  });

  factory QuizAttemptSummary.fromJson(Map<String, dynamic> json) {
    return QuizAttemptSummary(
      id: json['id']?.toString() ?? '',
      topic: json['topic']?.toString() ?? '',
      difficulty: json['difficulty']?.toString() ?? 'medium',
      totalQuestions: (json['total_questions'] as num?)?.toInt() ?? 0,
      score: (json['score'] as num?)?.toInt(),
      createdAt: json['created_at']?.toString() ?? '',
    );
  }
}
