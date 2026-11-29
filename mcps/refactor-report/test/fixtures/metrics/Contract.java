package fixture.metrics;

interface Contract {
  int first(int id);

  String second(int id);

  default int third(int id) {
    return id;
  }
}

abstract class Base {
  abstract int open(int id);

  int closed(int id) {
    return id;
  }
}
