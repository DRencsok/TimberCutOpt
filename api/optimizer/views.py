from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from cutopt.defaults import DEFAULT_KERF, DEFAULT_STOCK_LENGTHS, DEFAULT_TIME_LIMIT
from cutopt.errors import CutOptError
from cutopt.metrics import Metrics
from cutopt.models import Piece, Problem
from cutopt.solve import solve

from .serializers import SolveRequestSerializer, SolveResponseSerializer


class SolveView(APIView):
    @extend_schema(
        summary="Optimise a cut list",
        request=SolveRequestSerializer,
        responses={200: SolveResponseSerializer, 400: OpenApiResponse(description="Invalid input")},
        examples=[
            OpenApiExample(
                "Garden shed",
                value={
                    "pieces": [
                        {
                            "label": "wall stud",
                            "length": 1950,
                            "quantity": 16,
                            "section": "47x100 C24",
                        },
                        {
                            "label": "nogging",
                            "length": 550,
                            "quantity": 12,
                            "section": "47x100 C24",
                        },
                        {
                            "label": "rafter",
                            "length": 2150,
                            "quantity": 7,
                            "section": "47x150 C24",
                        },
                    ],
                    "stock_lengths": list(DEFAULT_STOCK_LENGTHS),
                    "kerf": DEFAULT_KERF,
                    "solver": "cp_sat",
                    "time_limit": DEFAULT_TIME_LIMIT,
                },
                request_only=True,
            )
        ],
    )
    def post(self, request):
        serializer = SolveRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            pieces = tuple(Piece(**piece) for piece in data["pieces"])
            problem = Problem.with_stock_lengths(pieces, data["stock_lengths"], data["kerf"])
            # time_limit is a budget for the whole request, split between sections (decision 25)
            sections = {piece.section for piece in problem.pieces}
            time_limit = data["time_limit"] / len(sections)
            boards = solve(problem, data["solver"], time_limit)

            metrics = Metrics.from_boards(boards)
        except CutOptError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        else:
            shopping_list = []
            for (section, length), qty in sorted(metrics.shopping_list.items()):
                shopping_list.append({"section": section, "length": length, "quantity": qty})

            response = SolveResponseSerializer(
                {
                    "solver": data["solver"],
                    "boards": boards,
                    "shopping_list": shopping_list,
                    "summary": metrics,
                }
            )
            return Response(response.data)


# Ping the API when the frontend loads so the API starts to wake. Exclude the ping from requests
class HealthView(APIView):
    throttle_classes = []

    @extend_schema(exclude=True)
    def get(self, request):
        return Response({"status": "ok"})
