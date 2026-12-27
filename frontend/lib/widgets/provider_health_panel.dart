import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../services/api_key_storage.dart';

class ProviderHealthPanel extends StatefulWidget {
  const ProviderHealthPanel({
    super.key,
    required this.api,
    required this.keyValues,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
  });

  final StudioApiClient api;
  final Map<ApiKeyProvider, String> keyValues;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;

  @override
  State<ProviderHealthPanel> createState() => _ProviderHealthPanelState();
}

class _ProviderHealthPanelState extends State<ProviderHealthPanel> {
  List<ProviderDescriptor> _providers = <ProviderDescriptor>[];
  final Map<String, ProviderPingResult> _pings = <String, ProviderPingResult>{};
  final Set<String> _pinging = <String>{};
  bool _loading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.api.listAllProviders();
      if (mounted) {
        setState(() {
          _providers = list;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = 'Unable to load provider registry: $e';
        });
      }
    }
  }

  Future<void> _ping(String providerId) async {
    setState(() => _pinging.add(providerId));
    try {
      final res = await widget.api.pingProvider(
        providerId: providerId,
        geminiKey: widget.keyValues[ApiKeyProvider.gemini],
        groqKey: widget.keyValues[ApiKeyProvider.groq],
        elevenLabsKey: widget.keyValues[ApiKeyProvider.elevenLabs],
        runwayKey: widget.keyValues[ApiKeyProvider.runway],
      );
      if (mounted) {
        setState(() {
          _pings[providerId] = res;
          _pinging.remove(providerId);
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _pings[providerId] = ProviderPingResult(
            providerId: providerId,
            available: false,
            status: 'error',
            latencyMs: 0,
            message: e.toString(),
          );
          _pinging.remove(providerId);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Text(
                'PROVIDER HEALTH DASHBOARD',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: widget.secondaryColor,
                ),
              ),
              const Spacer(),
              IconButton(
                tooltip: 'Refresh providers',
                onPressed: _loading ? null : _load,
                icon: const Icon(Icons.refresh, size: 16),
                color: widget.secondaryColor,
                visualDensity: VisualDensity.compact,
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Checks use safe read-only metadata endpoints — never billed generation.',
            style: TextStyle(fontSize: 11, color: widget.mutedColor),
          ),
          if (_loading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: LinearProgressIndicator(minHeight: 2),
            ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _error!,
                style: TextStyle(fontSize: 11, color: widget.inkColor),
              ),
            ),
          if (!_loading && _providers.isNotEmpty) ...<Widget>[
            const SizedBox(height: 8),
            for (final p in _providers)
              Container(
                margin: const EdgeInsets.only(top: 6),
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 8,
                ),
                decoration: BoxDecoration(
                  color: widget.subtleColor,
                  border: Border.all(color: widget.borderColor),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Row(
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Wrap(
                            spacing: 6,
                            runSpacing: 4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: <Widget>[
                              Text(
                                '[${p.domain.toUpperCase()}]',
                                style: TextStyle(
                                  fontSize: 10,
                                  fontWeight: FontWeight.w700,
                                  fontFamily: 'monospace',
                                  color: widget.secondaryColor,
                                ),
                              ),
                              Text(
                                p.label,
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                  color: widget.inkColor,
                                ),
                              ),
                              Text(
                                p.isPaid ? 'PAID' : 'FREE',
                                style: TextStyle(
                                  fontSize: 9,
                                  fontWeight: FontWeight.w700,
                                  fontFamily: 'monospace',
                                  color: widget.inkColor,
                                ),
                              ),
                              Text(
                                p.isLocal ? 'LOCAL' : 'ONLINE',
                                style: TextStyle(
                                  fontSize: 9,
                                  fontFamily: 'monospace',
                                  color: widget.mutedColor,
                                ),
                              ),
                              if (p.fallbackId != null)
                                Text(
                                  'fallback: ${p.fallbackId}',
                                  style: TextStyle(
                                    fontSize: 9,
                                    fontFamily: 'monospace',
                                    color: widget.mutedColor,
                                  ),
                                ),
                            ],
                          ),
                          if (_pings[p.id] != null) ...<Widget>[
                            const SizedBox(height: 3),
                            Text(
                              '${_pings[p.id]!.status.toUpperCase()} (${_pings[p.id]!.latencyMs.round()}ms) — ${_pings[p.id]!.message}',
                              style: TextStyle(
                                fontSize: 10,
                                fontFamily: 'monospace',
                                color: widget.secondaryColor,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    OutlinedButton(
                      onPressed: _pinging.contains(p.id)
                          ? null
                          : () => _ping(p.id),
                      child: Text(
                        _pinging.contains(p.id) ? '...' : 'Test',
                        style: const TextStyle(fontSize: 11),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }
}
