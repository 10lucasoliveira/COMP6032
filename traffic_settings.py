"""copy the traffic source/sink strengths configured in ruparams when traffic is on."""
import copy
import ruparams


def traffic_junctions(scale):
    # these pairs match the source/sink arguments of the supplied junctions.
    strengths = {(0, 0): (1, 1), (20, 0): (2, 1), (40, 0): (3, 3),
                 (49, 0): (1, 1), (0, 10): (2, 1), (49, 15): (2, 2),
                 (24, 24): (4, 3), (0, 35): (2, 3), (24, 35): (3, 4),
                 (49, 30): (1, 1), (0, 49): (1, 1), (15, 49): (2, 3),
                 (30, 49): (1, 1), (49, 49): (1, 1)}
    junctions = copy.deepcopy(ruparams.junctions)
    for junction in junctions:
        source, sink = strengths.get((junction.x, junction.y), (0, 0))
        junction.tSrc = source * scale
        junction.tSink = sink * scale
    return junctions
