import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';

class StoryAnalysisCard extends StatefulWidget {
  const StoryAnalysisCard({
    super.key,
    required this.api,
    required this.projectId,
    required this.geminiKey,
    required this.groqKey,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onCharactersImported,
  });

  final StudioApiClient api;
  final String projectId;
  final String? geminiKey;
  final String? groqKey;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final VoidCallback onCharactersImported;

  @override
  State<StoryAnalysisCard> createState() => _StoryAnalysisCardState();
}

class _StoryAnalysisCardState extends State<StoryAnalysisCard> {
  StoryAnalysisRecord? _record;
  bool _busy = false;
  String? _status;

  @override
  void initState() {
    super.initState();
    _loadLatest();
  }

  @override
  void didUpdateWidget(covariant StoryAnalysisCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.projectId != widget.projectId) {
      _loadLatest();
    }
  }

  Future<void> _loadLatest() async {
    try {
      final latest = await widget.api.getStoryAnalysis(widget.projectId);
      if (mounted) {
        setState(() => _record = latest);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _status = 'Unable to load saved story analysis: $e');
      }
    }
  }

  Future<void> _analyze() async {
    setState(() {
      _busy = true;
      _status = null;
    });
    try {
      final rec = await widget.api.analyzeStory(
        projectId: widget.projectId,
        geminiKey: widget.geminiKey,
        groqKey: widget.groqKey,
      );
      if (mounted) {
        setState(() {
          _record = rec;
          _busy = false;
          _status = 'Analyzed via ${rec.providerUsed}.';
        });
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _status = e.message;
        });
      }
    }
  }

  Future<void> _importCharacters() async {
    try {
      final count =
          await widget.api.importCharactersFromAnalysis(widget.projectId);
      if (mounted) {
        setState(() => _status = 'Imported $count new character(s).');
      }
      widget.onCharactersImported();
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _status = e.message);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final rec = _record;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Wrap(
                spacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Icon(Icons.psychology_outlined, size: 16, color: widget.secondaryColor),
                  Text(
                    'STORY ANALYSIS',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 1.2,
                      color: widget.secondaryColor,
                    ),
                  ),
                  if (rec != null)
                    Text(
                      'via ${rec.providerUsed}',
                      style: TextStyle(
                        fontSize: 10,
                        fontFamily: 'monospace',
                        color: widget.mutedColor,
                      ),
                    ),
                ],
              ),
              Wrap(
                spacing: 6,
                children: <Widget>[
                  if (rec != null && rec.characters.isNotEmpty)
                    OutlinedButton.icon(
                      onPressed: _importCharacters,
                      icon: const Icon(Icons.person_add_alt_1_outlined, size: 14),
                      label: const Text('Import Characters'),
                    ),
                  FilledButton.icon(
                    onPressed: _busy ? null : _analyze,
                    icon: _busy
                        ? SizedBox(
                            width: 12,
                            height: 12,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: widget.surfaceColor,
                            ),
                          )
                        : const Icon(Icons.auto_stories_outlined, size: 15),
                    label: Text(_busy ? 'Analyzing...' : 'Analyze Story'),
                  ),
                ],
              ),
            ],
          ),
          if (_status != null) ...<Widget>[
            const SizedBox(height: 6),
            Text(_status!, style: TextStyle(fontSize: 11, color: widget.mutedColor)),
          ],
          if (rec != null) ...<Widget>[
            const SizedBox(height: 10),
            if (rec.plotSummary.isNotEmpty)
              Text(
                rec.plotSummary,
                style: TextStyle(fontSize: 12, height: 1.4, color: widget.inkColor),
              ),
            if (rec.locations.isNotEmpty) ...<Widget>[
              const SizedBox(height: 6),
              Text(
                'Locations: ${rec.locations.join(', ')}',
                style: TextStyle(fontSize: 11, color: widget.secondaryColor),
              ),
            ],
            if (rec.relationships.isNotEmpty) ...<Widget>[
              const SizedBox(height: 4),
              Text(
                'Relationships: ${rec.relationships.join(' · ')}',
                style: TextStyle(fontSize: 11, color: widget.secondaryColor),
              ),
            ],
            if (rec.emotionalMoments.isNotEmpty) ...<Widget>[
              const SizedBox(height: 4),
              Text(
                'Moods: ${rec.emotionalMoments.take(5).map((m) => m['emotion']).join(', ')}',
                style: TextStyle(fontSize: 11, color: widget.mutedColor),
              ),
            ],
          ] else ...<Widget>[
            const SizedBox(height: 6),
            Text(
              'Click Analyze Story for offline rule-based breakdown (or add Gemini/Groq key for deeper analysis).',
              style: TextStyle(fontSize: 12, color: widget.mutedColor),
            ),
          ],
        ],
      ),
    );
  }
}
