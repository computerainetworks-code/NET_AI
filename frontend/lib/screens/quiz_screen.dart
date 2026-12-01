import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/quiz_models.dart';
import '../providers/app_state.dart';

class QuizScreen extends StatefulWidget {
  const QuizScreen({super.key});

  @override
  State<QuizScreen> createState() => _QuizScreenState();
}

class _QuizScreenState extends State<QuizScreen> {
  final TextEditingController _topicCtrl =
      TextEditingController(text: 'TCP Congestion Control & Subnetting');
  int _numQuestions = 5;
  String _difficulty = 'medium';
  final Set<String> _selectedTypes = {
    'multiple_choice',
    'fill_in_the_blank',
    'wireshark_packet_analysis',
  };

  final Map<int, String> _userAnswers = {};
  final Map<int, TextEditingController> _blankControllers = {};
  bool _submitted = false;

  @override
  void dispose() {
    _topicCtrl.dispose();
    for (final c in _blankControllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  TextEditingController _controllerFor(int qId) {
    return _blankControllers.putIfAbsent(qId, () => TextEditingController());
  }

  Future<void> _generate(AppState state) async {
    if (_topicCtrl.text.trim().isEmpty || _selectedTypes.isEmpty) return;
    _userAnswers.clear();
    for (final c in _blankControllers.values) {
      c.clear();
    }
    _submitted = false;
    await state.generateQuiz(
      topic: _topicCtrl.text.trim(),
      numQuestions: _numQuestions,
      difficulty: _difficulty,
      questionTypes: _selectedTypes.toList(),
    );
  }

  bool _isCorrect(QuizQuestion q) {
    final userAns = (_userAnswers[q.id] ?? '').trim().toLowerCase();
    final expected = q.correctAnswer.trim().toLowerCase();
    return userAns.isNotEmpty && userAns == expected;
  }

  Future<void> _submitQuiz(AppState state, QuizData quiz) async {
    final score = quiz.questions.where(_isCorrect).length;
    setState(() => _submitted = true);
    await state.submitQuizScore(answers: _userAnswers, score: score);
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final quiz = state.activeQuiz;
    final scheme = Theme.of(context).colorScheme;

    int score = 0;
    if (_submitted && quiz != null) {
      score = quiz.questions.where(_isCorrect).length;
    }

    return Scaffold(
      appBar: AppBar(title: const Text('NES 312 Practice Quiz')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Generate Structured Quiz',
                      style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _topicCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Course Topic',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      DropdownButton<String>(
                        value: _difficulty,
                        items: const [
                          DropdownMenuItem(value: 'easy', child: Text('Easy')),
                          DropdownMenuItem(value: 'medium', child: Text('Medium')),
                          DropdownMenuItem(value: 'hard', child: Text('Hard')),
                        ],
                        onChanged: (v) {
                          if (v != null) setState(() => _difficulty = v);
                        },
                      ),
                      DropdownButton<int>(
                        value: _numQuestions,
                        items: [3, 5, 8, 10]
                            .map((n) => DropdownMenuItem(
                                value: n, child: Text('$n Questions')))
                            .toList(),
                        onChanged: (v) {
                          if (v != null) setState(() => _numQuestions = v);
                        },
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    children: [
                      FilterChip(
                        label: const Text('Multiple Choice'),
                        selected: _selectedTypes.contains('multiple_choice'),
                        onSelected: (sel) => setState(() {
                          sel
                              ? _selectedTypes.add('multiple_choice')
                              : _selectedTypes.remove('multiple_choice');
                        }),
                      ),
                      FilterChip(
                        label: const Text('Fill in the Blank'),
                        selected: _selectedTypes.contains('fill_in_the_blank'),
                        onSelected: (sel) => setState(() {
                          sel
                              ? _selectedTypes.add('fill_in_the_blank')
                              : _selectedTypes.remove('fill_in_the_blank');
                        }),
                      ),
                      FilterChip(
                        label: const Text('Wireshark Analysis'),
                        selected:
                            _selectedTypes.contains('wireshark_packet_analysis'),
                        onSelected: (sel) => setState(() {
                          sel
                              ? _selectedTypes.add('wireshark_packet_analysis')
                              : _selectedTypes.remove('wireshark_packet_analysis');
                        }),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  FilledButton.icon(
                    onPressed:
                        state.isLoadingQuiz ? null : () => _generate(state),
                    icon: state.isLoadingQuiz
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.quiz_outlined),
                    label: Text(state.isLoadingQuiz
                        ? 'Generating Quiz...'
                        : 'Generate Quiz'),
                  ),
                ],
              ),
            ),
          ),
          if (state.quizError != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Card(
                color: scheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(state.quizError!,
                      style: TextStyle(color: scheme.onErrorContainer)),
                ),
              ),
            ),
          if (quiz != null) ...[
            const SizedBox(height: 16),
            if (_submitted)
              Card(
                color: scheme.primaryContainer,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text(
                    'Score Saved: $score / ${quiz.questions.length} (${((score / quiz.questions.length) * 100).round()}%)',
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(
                          color: scheme.onPrimaryContainer,
                          fontWeight: FontWeight.bold,
                        ),
                  ),
                ),
              ),
            const SizedBox(height: 8),
            for (final q in quiz.questions)
              _buildQuestionCard(context, q, scheme),
            const SizedBox(height: 12),
            if (!_submitted)
              FilledButton(
                onPressed: () => _submitQuiz(state, quiz),
                child: const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Text('Submit & Save Score'),
                ),
              ),
          ],
          if (state.quizHistory.isNotEmpty) ...[
            const SizedBox(height: 20),
            Text('Your Past Quiz Scores',
                style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            for (final att in state.quizHistory)
              Card(
                margin: const EdgeInsets.only(bottom: 6),
                child: ListTile(
                  leading: const Icon(Icons.assignment_turned_in_outlined),
                  title: Text(att.topic),
                  subtitle: Text('${att.difficulty.toUpperCase()} • ${att.totalQuestions} questions'),
                  trailing: Text(
                    att.score != null ? '${att.score}/${att.totalQuestions}' : 'In progress',
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _buildQuestionCard(
      BuildContext context, QuizQuestion q, ColorScheme scheme) {
    final correct = _isCorrect(q);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Chip(
                  visualDensity: VisualDensity.compact,
                  label: Text(q.questionType.replaceAll('_', ' ').toUpperCase()),
                ),
                const Spacer(),
                if (_submitted)
                  Icon(
                    correct ? Icons.check_circle : Icons.cancel,
                    color: correct ? Colors.green : scheme.error,
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'Q${q.id}. ${q.questionText}',
              style: Theme.of(context)
                  .textTheme
                  .titleSmall
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
            if (q.packetCaptureSnippet != null &&
                q.packetCaptureSnippet!.trim().isNotEmpty) ...[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: SelectableText(
                  q.packetCaptureSnippet!,
                  style: const TextStyle(fontFamily: 'monospace', fontSize: 12.5),
                ),
              ),
            ],
            const SizedBox(height: 10),
            if (q.options.isNotEmpty)
              for (final opt in q.options)
                RadioListTile<String>(
                  dense: true,
                  value: opt,
                  groupValue: _userAnswers[q.id],
                  title: Text(opt),
                  onChanged: _submitted
                      ? null
                      : (val) {
                          if (val != null) {
                            setState(() => _userAnswers[q.id] = val);
                          }
                        },
                )
            else
              TextField(
                controller: _controllerFor(q.id),
                enabled: !_submitted,
                decoration: const InputDecoration(
                  labelText: 'Your answer',
                  border: OutlineInputBorder(),
                ),
                onChanged: (val) => _userAnswers[q.id] = val,
              ),
            if (_submitted) ...[
              const Divider(height: 22),
              Text(
                'Correct Answer: ${q.correctAnswer}',
                style: TextStyle(
                  fontWeight: FontWeight.bold,
                  color: correct ? Colors.green : scheme.primary,
                ),
              ),
              const SizedBox(height: 6),
              Text('Explanation: ${q.explanation}'),
              const SizedBox(height: 4),
              Text(
                'Source: ${q.sourceReference}',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
