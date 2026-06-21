#!/usr/bin/env python3
"""
Корреляционный анализ экспертных оценок.

Используется для:
- Валидации методик оценки ВПО с помощью ИИ
- Сравнения результатов ML-моделей с экспертными оценками
- Вычисления значимости корреляций (p-value, confidence intervals)

Методология основана на предыдущей coursework по математической статистике.
"""

import json
import numpy as np
from scipy import stats
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass


@dataclass
class ExpertAssessment:
    """Экспертная оценка события/ситуации"""
    event_id: str
    expert_id: str
    confidence: float  # Уверенность эксперта (0-1)
    hybrid_score: float  # Гибридная оценка релевантности
    significance_1_10: Optional[float] = None  # Значимость по шкале 1-10


@dataclass
class AIModelPrediction:
    """Прогноз ИИ-модели"""
    event_id: str
    prediction_score: float
    model_version: str


def load_expert_data(filepath: str) -> List[ExpertAssessment]:
    """Загрузка данных экспертных оценок из CSV/JSON"""
    assessments = []
    
    with open(filepath, 'r', encoding='utf-8') as f:
        # Проверка формата файла
        first_line = f.readline().strip()
        
        if first_line.startswith('"event_id"'):
            # JSON формат
            data = json.load(f)
            for item in data:
                assessment = ExpertAssessment(
                    event_id=item['event_id'],
                    expert_id=item['expert_id'],
                    confidence=float(item['confidence']),
                    hybrid_score=float(item['hybrid_relevance_score']),
                    significance_1_10=float(item.get('significance_1_10', 0))
                )
                assessments.append(assessment)
        else:
            # CSV формат — использовать pandas или csv модуль
            print(f"CSV format detected: {filepath}")
            # TODO: Реализовать парсинг CSV
    
    return assessments


def compute_correlation(x: List[float], y: List[float]) -> Tuple[float, float]:
    """
    Вычисление корреляции и p-value.
    
    Args:
        x: Первый набор данных (например, оценки ИИ)
        y: Второй набор данных (например, экспертные оценки)
    
    Returns:
        (correlation_coefficient, p_value)
    """
    if len(x) != len(y):
        raise ValueError("Data sets must have same length")
    
    if len(x) < 3:
        raise ValueError("Need at least 3 data points for correlation")
    
    # Пирسون корреляция
    corr, p_value = stats.pearsonr(x, y)
    
    return corr, p_value


def compute_spearman_correlation(x: List[float], y: List[float]) -> Tuple[float, float]:
    """Вычисление ранговой корреляции Спирмена"""
    if len(x) != len(y):
        raise ValueError("Data sets must have same length")
    
    corr, p_value = stats.spearmanr(x, y)
    return corr, p_value


def compute_confidence_interval(
    correlation: float, 
    n: int, 
    alpha: float = 0.05
) -> Tuple[float, float]:
    """
    Вычисление доверительного интервала для корреляции
    
    Использует Фишера's z-transformation
    """
    # Фишера's transformation
    z_r = np.arctanh(correlation)
    
    # Стандартная ошибка
    se = 1 / np.sqrt(n - 3)
    
    # Критическое значение
    z_critical = stats.norm.ppf(1 - alpha/2)
    
    # Доверительный интервал для z
    z_lower = z_r - z_critical * se
    z_upper = z_r + z_critical * se
    
    # Обратная transformation
    ci_lower = np.tanh(z_lower)
    ci_upper = np.tanh(z_upper)
    
    return ci_lower, ci_upper


def validate_expert_vs_ai(
    ai_predictions: List[AIModelPrediction],
    expert_assessments: List[ExpertAssessment]
) -> Dict:
    """
    Валидация ИИ-прогнозов против экспертных оценок.
    
    Returns comprehensive validation report.
    """
    # Matching by event_id
    matched_pairs = []
    
    for ai_pred in ai_predictions:
        for expert in expert_assessments:
            if ai_pred.event_id == expert.event_id:
                matched_pairs.append({
                    'event_id': ai_pred.event_id,
                    'ai_score': ai_pred.prediction_score,
                    'expert_confidence': expert.confidence,
                    'expert_hybrid_score': expert.hybrid_score,
                    'expert_significance': expert.significance_1_10
                })
                break
    
    if not matched_pairs:
        return {
            'status': 'no_matches',
            'message': 'No matching events found between AI predictions and expert assessments'
        }
    
    # Извлечение данных для анализа
    ai_scores = [p['ai_score'] for p in matched_pairs]
    expert_confidence = [p['expert_confidence'] for p in matched_pairs]
    expert_hybrid = [p['expert_hybrid_score'] for p in matched_pairs]
    
    # Корреляции
    pearson_corr, pearson_p = compute_correlation(ai_scores, expert_confidence)
    spearman_corr, spearman_p = compute_spearman_correlation(ai_scores, expert_confidence)
    
    # Доверительные интервалы
    ci_lower, ci_upper = compute_confidence_interval(pearson_corr, len(matched_pairs))
    
    # Статистические метрики
    mean_diff = np.mean(np.array(ai_scores) - np.array(expert_confidence))
    rmse = np.sqrt(np.mean((np.array(ai_scores) - np.array(expert_confidence)) ** 2))
    mae = np.mean(np.abs(np.array(ai_scores) - np.array(expert_confidence)))
    
    # Категории согласия (qualitative agreement)
    strong_agreement = sum(1 for p in matched_pairs 
                          if abs(p['ai_score'] - p['expert_confidence']) < 0.2)
    moderate_agreement = sum(1 for p in matched_pairs 
                            if 0.2 <= abs(p['ai_score'] - p['expert_confidence']) < 0.5)
    weak_agreement = len(matched_pairs) - strong_agreement - moderate_agreement
    
    return {
        'status': 'validated',
        'sample_size': len(matched_pairs),
        'pearson_correlation': {
            'value': round(pearson_corr, 4),
            'p_value': round(pearson_p, 4),
            'confidence_interval': [round(ci_lower, 4), round(ci_upper, 4)]
        },
        'spearman_correlation': {
            'value': round(spearman_corr, 4),
            'p_value': round(spearman_p, 4)
        },
        'agreement_metrics': {
            'strong_agreement': strong_agreement,
            'moderate_agreement': moderate_agreement,
            'weak_agreement': weak_agreement,
            'strong_agreement_percentage': round(100 * strong_agreement / len(matched_pairs), 2)
        },
        'error_metrics': {
            'mean_difference': round(mean_diff, 4),
            'rmse': round(rmse, 4),
            'mae': round(mae, 4)
        },
        'matched_events': matched_pairs[:10]  # First 10 for inspection
    }


def compute_significance_correlation(
    events_with_expert_scores: List[ExpertAssessment],
    ai_scores: Dict[str, float]  # event_id -> score
) -> Dict:
    """
    Корреляционный анализ значимости экспертных оценок.
    
    Проверяет, коррелируют ли оценки значимости с другими метриками.
    """
    if not ai_scores:
        return {'status': 'no_ai_data'}
    
    # Matching events
    matched = []
    for event in events_with_expert_scores:
        if event.event_id in ai_scores:
            matched.append({
                'event_id': event.event_id,
                'significance': event.significance_1_10,
                'ai_score': ai_scores[event.event_id],
                'confidence': event.confidence
            })
    
    if len(matched) < 3:
        return {'status': 'insufficient_data', 'count': len(matched)}
    
    # Корреляция значимости с AI-оценками
    significances = [m['significance'] for m in matched]
    ai_scores_list = [m['ai_score'] for m in matched]
    
    corr, p_value = compute_correlation(significances, ai_scores_list)
    
    return {
        'status': 'analyzed',
        'sample_size': len(matched),
        'significance_vs_ai': {
            'correlation': round(corr, 4),
            'p_value': round(p_value, 4)
        },
        'significance_vs_confidence': compute_correlation(significances, [m['confidence'] for m in matched])
    }


def main():
    """Пример использования"""
    print("Корреляционный анализ экспертных оценок")
    print("=" * 50)
    
    # Загрузка данных (примеры путей)
    expert_data_path = "/home/maksim/materials/kontrolnaya/expert_dataset.csv"
    
    try:
        assessments = load_expert_data(expert_data_path)
        print(f"Loaded {len(assessments)} expert assessments")
        
        # Валидация (требуются AI predictions)
        # ai_predictions = [...]  # Заполнить данными
        
        # Корреляционный анализ значимости
        # significance_analysis = compute_significance_correlation(assessments, {})
        
    except FileNotFoundError:
        print(f"File not found: {expert_data_path}")
        print("Use existing data from /home/maksim/materials/kontrolnaya/")


if __name__ == "__main__":
    main()
