import 'package:flutter/material.dart';

class AboutScreen extends StatelessWidget {
  const AboutScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('About Net.ai')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.hub, size: 36, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(width: 12),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Net.ai (v1.0.0)',
                              style: Theme.of(context).textTheme.headlineSmall),
                          Text('NES 312 — Computer Networks Teaching Assistant',
                              style: Theme.of(context).textTheme.bodyMedium),
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  const Text(
                    'Net.ai is an AI-powered Socratic teaching assistant built for Computer Networks (NES 312) at Jordan University of Science and Technology (JUST). '
                    'It combines a FastAPI + LangGraph + Gemini backend, local ChromaDB RAG grounded in Kurose & Ross and Tanenbaum, deterministic Python networking calculators, Graphviz/Pillow diagram generation, structured quizzes, and automated MP4 educational videos.',
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          const Card(
            child: Padding(
              padding: EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Copyright-Free Educational License (MIT)',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                  SizedBox(height: 8),
                  Text(
                    'This project is open-source and copyright-free for educational use: any student or professor at JUST (and anywhere else) may freely use, modify, share, and build upon this software for any purpose without restriction.',
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
